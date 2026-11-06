"""Own one evidence snapshot and give each plugin a disposable projection."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from alphadiana.results.artifacts import Artifacts


def _relative_file(root: Path, reference: str) -> Path:
    relative = Path(reference)
    path = (root / relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(root):
        raise ValueError("Evidence reference escapes its artifact directory")
    return path


@dataclass(frozen=True)
class _ProjectedArtifacts(Artifacts):
    original_paths: dict[Path, Path]

    def provenance_path(self, path: Path) -> Path:
        return self.original_paths[path]


class EvidenceSnapshot:
    """Copy declared inputs once; plugins cannot change another plugin's view.

    The source need not stop existing for the projection to work. The snapshot
    describes the bytes admitted at this boundary, not a live writer transaction.
    Large sidecars stay on disk rather than in a process-wide memory cache.
    """

    def __init__(self, source: Artifacts, directory: Path):
        directory.mkdir()
        content = source.path.read_bytes()
        self.provenance = {
            "path": str(source.path),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
        self.name = source.path.name
        self.source_path = source.path
        admitted = directory / self.name
        admitted.write_bytes(content)
        self.rows = Artifacts(admitted).records(latest=False)
        self.manifest = copy.deepcopy(source.manifest())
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
                            _relative_file(root, value),
                        )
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
        rows = copy.deepcopy(self.rows)
        for index, row in enumerate(rows):
            row["artifact_origin"] = str(root)
            for key in (row.get("artifact_manifest") or {}).get("files", {}):
                if key == "workspace_files":
                    workspace = row["artifact_manifest"]["files"][key]
                    for name in workspace:
                        workspace[name] = copied[
                            self.references[index, "workspace", name]
                        ].as_posix()
                    continue
                source = self.references.get((index, "files", key))
                if source is not None:
                    relative = copied[source]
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
        return _ProjectedArtifacts(path, originals)
