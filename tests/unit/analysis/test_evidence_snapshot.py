"""Plugins share admitted facts while owning independent disposable files."""

import hashlib
import json
from pathlib import Path

from alphadiana.analysis.evidence import EvidenceSnapshot
from alphadiana.analysis.measurements import Measurement
from alphadiana.analysis.pipeline import Analyzer
from alphadiana.results.artifacts import Artifacts


def test_plugins_see_one_snapshot_despite_source_and_projection_mutation(tmp_path):
    source = tmp_path / "run.jsonl"
    sidecar = tmp_path / "run" / "artifacts" / "trace.json"
    sidecar.parent.mkdir(parents=True)
    sidecar.write_text("original sidecar")
    row = {
        "task_id": "original",
        "artifact_manifest": {
            "files": {
                "normalized_trace": "trace.json",
                "workspace_files": {"runtime.json": "trace.json"},
            }
        },
    }
    content = json.dumps(row) + "\n"
    source.write_text(content)
    seen = []

    class Plugin:
        def __init__(self, name):
            self.name = name

        def measure(self, artifacts):
            (artifact,) = artifacts
            rows = artifact.records()
            retained = artifact.file(rows[0], "normalized_trace")
            workspace_ref = rows[0]["artifact_manifest"]["files"]["workspace_files"][
                "runtime.json"
            ]
            assert (
                artifact.artifact_root(rows[0]) / workspace_ref
            ).read_text() == "original sidecar"
            seen.append((rows[0]["task_id"], retained.read_text(), artifact.path.stem))
            source.write_text(json.dumps({"task_id": "changed source"}) + "\n")
            sidecar.write_text("changed source sidecar")
            artifact.path.write_text(
                json.dumps({"task_id": "changed projection"}) + "\n"
            )
            retained.write_text("changed projection sidecar")
            return Measurement({}, [], {})

    result = Analyzer(source, plugins=[Plugin("first"), Plugin("second")]).compute()
    assert seen == [("original", "original sidecar", "run")] * 2
    assert result["sources"] == [
        {"path": str(source), "sha256": hashlib.sha256(content.encode()).hexdigest()}
    ]
    assert not list(tmp_path.glob("diana-analysis-*"))


def test_snapshot_reads_result_once_and_retains_projected_identity(
    tmp_path, monkeypatch
):
    path = tmp_path / "run.jsonl"
    content = (
        b'\r\n{"task_id":"first"}\r\n' + b" " * (1024 * 1024) + b'\n{"task_id":"last"}'
    )
    path.write_bytes(content)
    original = Artifacts(path)
    opens = []
    open_file = Path.open

    def track_source(file, *args, **kwargs):
        if file == path:
            opens.append(file)
        return open_file(file, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track_source)
    frozen = EvidenceSnapshot(original, tmp_path / "frozen")
    assert opens == [path]
    digest = hashlib.sha256(content).hexdigest()
    assert frozen.provenance["sha256"] == digest
    projected = frozen.project(tmp_path / "projected")
    assert projected.result_digest() == digest
    assert [row["task_id"] for row in projected.records()] == ["first", "last"]

    nested = EvidenceSnapshot(projected, tmp_path / "nested")
    assert (
        nested.provenance["sha256"]
        == hashlib.sha256(projected.path.read_bytes()).hexdigest()
    )
    assert nested.provenance["sha256"] != digest
    assert nested.project(tmp_path / "reprojected").result_digest() == digest
