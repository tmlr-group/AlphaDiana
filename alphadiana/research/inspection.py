"""Bind existing workflow readers to one source row and bounded workspace files."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from alphacore.storage import read_bytes

from alphadiana.measurement.contracts import public_solver_content
from alphadiana.results.artifacts import WORKFLOW_SIDECARS, Artifacts
from alphadiana.results.store import _redact_for_persistence
from alphadiana.review.contracts import canonical
from alphadiana.review.evidence import SOURCE_LIMIT, ReviewConflict, resolve, rows


@dataclass(frozen=True)
class _WorkspaceArtifacts(Artifacts):
    root: Path
    run_id: str
    directory: Path
    original_digest: str
    retained: dict = field(default_factory=dict)

    def _retain(self, relative):
        name = str(relative)
        if name in self.retained:
            return self.retained[name][0]
        remaining = SOURCE_LIMIT - sum(item[2] for item in self.retained.values())
        raw = read_bytes(self.root, name, limit=max(1, remaining))
        if len(raw) > remaining:
            raise ValueError("Selected workflow evidence exceeds 64 MiB")
        target = self.directory / str(len(self.retained)) / Path(name).name
        target.parent.mkdir()
        target.write_bytes(raw)
        self.retained[name] = (target, hashlib.sha256(raw).hexdigest(), len(raw))
        return target

    def artifact_root(self, record):
        root = self.root / self.run_id / "artifacts"
        if record.get("artifact_origin") not in (None, str(root)):
            raise ValueError("Workflow artifacts must belong to the selected run")
        return root

    def file(self, record, key):
        reference = (record.get("artifact_manifest") or {}).get("files", {}).get(key)
        if reference is None:
            return None
        root = self.artifact_root(record)
        if isinstance(reference, dict):
            # External originals need an explicit operator import. HTTP readers
            # consume only the run's existing content-addressed retained copy.
            digest = reference.get("sha256")
            if (
                reference.get("access") != "read_only_post_run"
                or not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
                or type(reference.get("bytes")) is not int
                or reference["bytes"] < 0
                or not isinstance(reference.get("path"), str)
                or not Path(reference["path"]).is_absolute()
            ):
                raise ValueError("Invalid retained workflow artifact identity")
            path = self._retain(
                Path(self.run_id)
                / "artifacts"
                / "retained"
                / digest
                / Path(reference["path"]).name
            )
            raw = path.read_bytes()
            if (
                len(raw) != reference["bytes"]
                or hashlib.sha256(raw).hexdigest() != digest
            ):
                raise ValueError("Retained workflow artifact content changed")
            return path
        if not isinstance(reference, str):
            raise TypeError("Workflow artifact must be a file reference")
        if key in {"logprobs_float", "logprobs_int16"}:
            root = root.parent
        relative = Path(reference)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError("Workflow artifact escapes the selected run")
        return self._retain(root.relative_to(self.root) / relative)

    def workspace_file(self, record, name):
        manifest = record.get("artifact_manifest") or {}
        reference = (manifest.get("files", {}).get("workspace_files") or {}).get(name)
        if reference is None:
            return None
        local = manifest.get("local_artifact_root")
        if (
            not isinstance(local, str)
            or not isinstance(reference, str)
            or not Path(reference).is_relative_to(Path(local))
        ):
            raise ValueError("Workspace evidence must belong to the declared attempt")
        return self.file(
            {**record, "artifact_manifest": {"files": {"workspace": reference}}},
            "workspace",
        )

    def sidecar(self, suffix):
        if suffix not in WORKFLOW_SIDECARS:
            raise ValueError("Unsupported workflow sidecar")
        try:
            return self._retain(self.run_id + suffix)
        except FileNotFoundError:
            return None

    def observation_source(self, record):
        if record.get("rescoring"):
            raise ValueError("Open the original execution to inspect provider capture")
        return self

    def result_digest(self):
        return self.original_digest

    def provenance_path(self, path):
        for name, (retained, _, _) in self.retained.items():
            if path == retained:
                return self.root / name
        return path

    def verify(self):
        for name, (_, digest, size) in self.retained.items():
            raw = read_bytes(self.root, name, limit=max(1, size))
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ReviewConflict("Workflow evidence changed; reload the source")


class WorkflowInspection:
    def __init__(self, root, *, mask):
        self.root, self.mask = root, mask

    def graph(self, *, source):
        record = resolve(self.root, source)
        content, _ = rows(self.root, source["run_id"])
        original_digest = hashlib.sha256(content).hexdigest()
        with TemporaryDirectory(prefix="diana-workflow-") as directory:
            directory = Path(directory)
            result = directory / "source.jsonl"
            result.write_bytes(content)
            artifacts = _WorkspaceArtifacts(
                result, self.root, source["run_id"], directory, original_digest
            )
            graph = artifacts.information_flow(record)
            artifacts.verify()
        current, _ = rows(self.root, source["run_id"])
        if current != content:
            raise ReviewConflict("Result changed; reload the selected source")
        resolve(self.root, source)
        graph["source"] = source
        graph["identity"]["source_sha256"] = source["sha256"]
        projected = public_solver_content(graph)
        # Graph labels describe events; protected payload fields stay removed.
        for before, after in zip(graph["nodes"], projected["nodes"]):
            after["label"] = before["label"]
        projected = self.mask(_redact_for_persistence(projected))
        projected["projection"] = {
            "policy": "diana.persistence-mask.v1",
            "masked": canonical(projected) != canonical(graph),
        }
        return projected
