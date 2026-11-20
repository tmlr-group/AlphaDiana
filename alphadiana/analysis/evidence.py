"""Own one evidence snapshot and give each plugin a disposable projection."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from alphadiana.results.artifacts import Artifacts, WORKFLOW_SIDECARS, ARTIFACT_LOCATION_METADATA


def _relative_file(root: Path, reference: str) -> Path:
    relative = Path(reference)
    path = (root / relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(root):
        raise ValueError("Evidence reference escapes its artifact directory")
    return path


@dataclass(frozen=True)
class _ProjectedArtifacts(Artifacts):
    original_paths: dict[Path, Path]
    observation_sidecars: dict[str, Path]
    original_digest: str
    execution_source: Artifacts | None
    external_files: dict[tuple[str, str], Path]
    saved_campaign_binding: bytes | None

    def campaign_binding(self):
        return self.saved_campaign_binding

    def file(self, record, key):
        reference = (record.get("artifact_manifest") or {}).get("files", {}).get(key)
        if isinstance(reference, dict):
            identity = (reference.get("path"), reference.get("sha256"))
            if identity not in self.external_files:
                raise ValueError("External evidence was not admitted into this snapshot")
            path = self.external_files[identity]
            raw = path.read_bytes()
            if (len(raw) != reference.get("bytes")
                or hashlib.sha256(raw).hexdigest() != reference.get("sha256")):
                raise ValueError("Frozen external evidence content changed")
            return path
        return super().file(record, key)

    def result_digest(self) -> str:
        return self.original_digest

    def sidecar(self, suffix: str) -> Path | None:
        return self.observation_sidecars.get(suffix)

    def rescore_source(self) -> Artifacts | None:
        return self.execution_source

    def provenance_path(self, path: Path) -> Path:
        if path in self.original_paths:
            return self.original_paths[path]
        if self.execution_source is not None:
            return self.execution_source.provenance_path(path)
        return path


class EvidenceSnapshot:
    """Copy declared inputs once; plugins cannot change another plugin's view.

    The source need not stop existing for the projection to work. The snapshot
    describes the bytes admitted at this boundary, not a live writer transaction.
    Large sidecars stay on disk rather than in a process-wide memory cache.
    """

    def __init__(self, source: Artifacts, directory: Path, visited: frozenset[Path] = frozenset()):
        if source.path in visited:
            raise ValueError("Cycle in rescoring provenance")
        visited = visited | {source.path}
        directory.mkdir()
        self.name = source.path.name
        self.source_path = source.path
        admitted = directory / self.name
        digest = hashlib.sha256()
        with source.path.open("rb") as stream, admitted.open("wb") as retained:
            while block := stream.read(1024 * 1024):
                retained.write(block)
                digest.update(block)
        admitted_digest = digest.hexdigest()
        self.provenance = {
            "path": str(source.path),
            "sha256": admitted_digest,
        }
        # A projected source can report an original run identity that differs
        # from the bytes saved for this snapshot.
        self.digest = (
            admitted_digest if type(source) is Artifacts else source.result_digest()
        )
        self.sidecars = {}
        for suffix in WORKFLOW_SIDECARS:
            original = source.sidecar(suffix)
            if original is not None:
                retained = directory / original.name
                shutil.copyfile(original, retained)
                self.sidecars[suffix] = retained
        parent = source.rescore_source()
        self.execution_source = (
            EvidenceSnapshot(parent, directory / "execution-source", visited)
            if parent is not None else None
        )
        self.rows = Artifacts(admitted).records(latest=False)
        self.manifest = copy.deepcopy(source.manifest())
        self.campaign_binding = source.campaign_binding()
        self.files: dict[Path, Path] = {}
        self.references: dict[tuple[int, str, str], Path] = {}
        for index, row in enumerate(self.rows):
            root = source.artifact_root(row)
            for key, reference in (
                (row.get("artifact_manifest") or {}).get("files", {}).items()
            ):
                if key == "workspace_files":
                    for name, value in reference.items():
                        self._retain(
                            directory,
                            index,
                            "workspace",
                            name,
                            source.workspace_file(row, name)
                            if row["artifact_manifest"].get("local_artifact_root")
                            else _relative_file(root, value),
                        )
                    continue
                if key in ARTIFACT_LOCATION_METADATA:
                    continue
                path = source.file(row, key)
                if path is not None:
                    self._retain(directory, index, "files", key, path)
            for key, reference in row.get("task_attachments", {}).items():
                path = _relative_file(root, reference["path"])
                self._retain(directory, index, "attachments", key, path)

    def _retain(self, directory: Path, index: int, kind: str, key: str, path: Path):
        if path not in self.files:
            target = directory / "files" / str(len(self.files)) / path.name
            target.parent.mkdir(parents=True)
            shutil.copyfile(path, target)
            self.files[path] = target
        self.references[index, kind, key] = self.files[path]

    def project(self, directory: Path) -> Artifacts:
        """Materialize an independent view with the original run name."""
        directory.mkdir()
        path = directory / self.name
        # Artifacts requires an existing JSONL file at construction.
        path.touch()
        store = Artifacts(path).store
        root = store.artifacts_dir
        root.mkdir(parents=True)
        copied = {}
        originals = {path: self.source_path}
        source_names = {retained: original for original, retained in self.files.items()}
        for index, source in enumerate(self.files.values()):
            relative = Path("frozen") / str(index) / source.name
            target = root / relative
            target.parent.mkdir(parents=True)
            shutil.copyfile(source, target)
            copied[source] = relative
            originals[target] = source_names[source]
        external_files = {}
        rows = copy.deepcopy(self.rows)
        for index, row in enumerate(rows):
            scoped_copies = {}

            def scoped_copy(retained):
                if retained not in scoped_copies:
                    relative = Path("frozen-workspaces") / str(index) / str(len(scoped_copies)) / retained.name
                    target = root / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(retained, target)
                    originals[target] = source_names[retained]
                    scoped_copies[retained] = relative
                return scoped_copies[retained]

            row["artifact_origin"] = str(root)
            for key in (row.get("artifact_manifest") or {}).get("files", {}):
                if key == "workspace_files":
                    workspace = row["artifact_manifest"]["files"][key]
                    local = Path("frozen-workspaces") / str(index)
                    if row["artifact_manifest"].get("local_artifact_root"):
                        row["artifact_manifest"]["local_artifact_root"] = local.as_posix()
                    for name in workspace:
                        retained = self.references[index, "workspace", name]
                        relative = scoped_copy(retained)
                        workspace[name] = relative.as_posix()
                    continue
                source = self.references.get((index, "files", key))
                if source is not None:
                    relative = copied[source]
                    reference = row["artifact_manifest"]["files"][key]
                    if isinstance(reference, dict):
                        external_files[reference["path"], reference["sha256"]] = root / relative
                        continue
                    if row["artifact_manifest"].get("local_artifact_root"):
                        local = Path("frozen-workspaces") / str(index)
                        row["artifact_manifest"]["local_artifact_root"] = local.as_posix()
                        relative = scoped_copy(source)
                    if key in {"logprobs_float", "logprobs_int16"}:
                        relative = Path("artifacts") / relative
                    row["artifact_manifest"]["files"][key] = relative.as_posix()
            for key, reference in row.get("task_attachments", {}).items():
                reference["path"] = copied[
                    self.references[index, "attachments", key]
                ].as_posix()
        path.write_text(
            "".join(
                json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                for row in rows
            )
        )
        store.save_manifest(copy.deepcopy(self.manifest))
        sidecars = {}
        for suffix, retained in self.sidecars.items():
            target = path.with_suffix(suffix)
            shutil.copyfile(retained, target)
            sidecars[suffix] = target
            originals[target] = self.source_path.with_suffix(suffix)
        parent = (
            self.execution_source.project(directory / "execution-source")
            if self.execution_source is not None else None
        )
        return _ProjectedArtifacts(
            path, originals, sidecars, self.digest, parent,
            external_files, self.campaign_binding,
        )
