"""Workflow evidence survives disposable analysis views with original identity."""
import hashlib
import json
from pathlib import Path

import pytest

from alphadiana.analysis.evidence import EvidenceSnapshot
from alphadiana.analysis.measurements import Measurement
from alphadiana.analysis.pipeline import Analyzer
from alphadiana.analysis.workflow import WorkflowMetrics
from tests.unit.analysis.test_workflow import record, source


def test_workflow_sidecar_is_frozen_before_any_plugin(tmp_path):
    row = record()
    row["token_usage"] = {}
    artifacts = source(tmp_path, [row])
    ledger = artifacts.path.with_suffix(".workflow-usage.json")
    ledger.write_text(json.dumps({
        "schema_version": 1, "scope": "exclusive_service_single_attempt",
        "result_sha256": hashlib.sha256(artifacts.path.read_bytes()).hexdigest(),
        "execution_id": "e", "task_id": "t", "complete": True,
        "input_tokens": 23, "output_tokens": 17, "requests": 1,
    }))

    class ChangeSource:
        name = "change_source"

        def measure(self, admitted):
            artifacts.path.write_text("invalid live source")
            ledger.write_text("invalid live ledger")
            return Measurement()

    result = Analyzer(artifacts, plugins=[ChangeSource(), WorkflowMetrics()]).compute()
    summary = result["analyses"]["workflow"]["tables"]["summary"][0]
    assert summary["total_input_tokens"] == 23
    assert summary["total_output_tokens"] == 17


def test_workspace_and_declared_native_alias_remain_identical(tmp_path):
    row = record()
    relative = "attempts/a/t/workspace/session.jsonl"
    row["artifact_manifest"] = {"local_artifact_root": "attempts/a/t", "files": {
        "session_trace": relative, "workspace_files": {"session.jsonl": relative},
    }}
    artifacts = source(tmp_path, [row])
    original = artifacts.store.artifacts_dir / relative
    original.parent.mkdir(parents=True)
    original.write_text('{"native": "retained"}')
    snapshot = EvidenceSnapshot(artifacts, tmp_path / "frozen")
    projected = snapshot.project(tmp_path / "projected")
    admitted = projected.records()[0]
    assert projected.file(admitted, "session_trace") == projected.workspace_file(admitted, "session.jsonl")
    assert projected.provenance_path(projected.file(admitted, "session_trace")) == original


def test_projection_cannot_rebind_outside_attempt_workspace(tmp_path):
    row = record()
    row["artifact_manifest"] = {"local_artifact_root": "attempts/a/t", "files": {
        "workspace_files": {"session.jsonl": "outside.jsonl"},
    }}
    artifacts = source(tmp_path, [row])
    root = artifacts.store.artifacts_dir
    root.mkdir(parents=True, exist_ok=True)
    (root / "outside.jsonl").write_text('{"native": "outside attempt"}')
    with pytest.raises(ValueError, match="escapes its task attempt"):
        EvidenceSnapshot(artifacts, tmp_path / "frozen")


def test_tracked_attempt_identity_agrees_between_metrics_and_graph(tmp_path):
    from alphadiana.services.evaluation.data_loader import DataLoader

    row = record()
    row["attempt_id"] = "admitted-attempt"
    row["artifact_manifest"] = {"attempt_id": "archived-artifacts", "files": {}}
    artifacts = source(tmp_path, [row])
    loader = DataLoader(str(tmp_path))
    attempts = loader.get_workflow("run")["tables"]["attempts"]
    assert attempts[0]["attempt_id"] == "admitted-attempt"
    graph = loader.get_information_flow("run", "t", attempt_id="admitted-attempt")
    assert graph["identity"]["attempt_id"] == "admitted-attempt"
    assert loader.get_information_flow("run", "t", attempt_id="different") is None



def test_external_readonly_file_is_frozen_and_hash_verified(tmp_path):
    row = record()
    raw = b'{"native": "external"}'
    digest = hashlib.sha256(raw).hexdigest()
    row["artifact_manifest"] = {"files": {
        "native": {"path": "/unavailable/native/result.json", "bytes": len(raw),
                   "sha256": digest, "access": "read_only_post_run"},
        "gateway_log_source": "/container/metadata-only.log",
        "artifact_root": "/container/native-artifacts",
    }}
    artifacts = source(tmp_path, [row])
    retained = artifacts.store.artifacts_dir / "retained" / digest / "result.json"
    retained.parent.mkdir(parents=True)
    retained.write_bytes(raw)
    snapshot = EvidenceSnapshot(artifacts, tmp_path / "external-frozen")
    projected = snapshot.project(tmp_path / "external-projected")
    admitted = projected.records()[0]
    retained.write_bytes(b"changed after admission")
    assert projected.file(admitted, "native").read_bytes() == raw
    assert admitted["artifact_manifest"]["files"]["gateway_log_source"] == "/container/metadata-only.log"
    with pytest.raises(ValueError, match="content changed"):
        artifacts.file(row, "native")


def test_arbitrary_absolute_reference_is_not_location_metadata(tmp_path):
    row = record()
    row["artifact_manifest"] = {"files": {"unexpected": "/etc/passwd"}}
    artifacts = source(tmp_path, [row])
    with pytest.raises(ValueError, match="escapes"):
        EvidenceSnapshot(artifacts, tmp_path / "invalid-frozen")
