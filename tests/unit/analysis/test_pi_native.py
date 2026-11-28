"""Pi Harbor's real tool call must survive offline import without harness edits."""

import hashlib
import json
from pathlib import Path

import pytest

from alphadiana.results.artifacts import Artifacts


def write_reference(record, key, path, content):
    path.write_text(content, encoding="utf-8")
    raw = path.read_bytes()
    record["artifact_manifest"]["files"][key] = {
        "path": str(path),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "access": "read_only_post_run",
    }


@pytest.fixture
def native_run(tmp_path):
    capture = json.loads(Path("tests/fixtures/pi-harbor-native.json").read_text())
    record = capture["record"]
    job = tmp_path / "native-job"
    trial = job / capture["trial"]["trial_name"]
    (trial / "agent").mkdir(parents=True)
    record.update(correct=False, score=0, score_status="valid_scored")
    record["metadata"] = {"harbor_job_dir": str(job), "harbor_trial_name": trial.name}
    record["artifact_manifest"] = {"kind": "harbor_external_read_only", "files": {}}
    write_reference(
        record,
        "harbor_trial_result",
        trial / "result.json",
        json.dumps(capture["trial"]),
    )
    write_reference(
        record,
        "pi_jsonl",
        trial / "agent/pi.jsonl",
        "\n".join(map(json.dumps, capture["events"])),
    )
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    return Artifacts(path), record, capture, trial


def test_real_pi_models_tool_result_reasoning_and_tokens_reopen(native_run):
    source, record, _, _ = native_run
    graph = source.information_flow(record)
    assert graph["coverage"]["projection"] == "_pi_native_events"
    models = [node for node in graph["nodes"] if node.get("kind") == "model_response"]
    tools = [node for node in graph["nodes"] if node.get("kind") == "tool_call"]
    assert len(models) == 2 and len(tools) == 1
    assert len(tools[0]["outputs"]) == 1 and tools[0]["inputs"]
    assert (
        tools[0]["source"]["native_call_id"] == "call_ba70d3243fc9f402|b754f010b6780c90"
    )
    assert "main.db-wal" in json.dumps(tools[0]["outputs"])
    assert sum(node["usage"]["input"] for node in models) == 3776
    assert sum(node["usage"]["output"] for node in models) == 156
    assert all("cost" not in node["usage"] for node in models)
    assert any(node.get("kind") == "reasoning" for node in graph["nodes"])
    assert not graph["coverage"]["diagnostics"]
    assert not any(edge["kind"] == "control" for edge in graph["edges"])
    assert Artifacts(source.path).information_flow(source.records()[0]) == graph


@pytest.mark.parametrize(
    "fault", ["digest", "trial", "task", "escape", "prompt", "shape"]
)
def test_pi_rejects_changed_or_misbound_external_evidence(native_run, fault):
    source, record, capture, trial = native_run
    if fault == "digest":
        path = trial / "agent/pi.jsonl"
        path.write_text(path.read_text() + " ")
    elif fault in {"trial", "task", "shape"}:
        if fault == "trial":
            capture["trial"]["id"] = "another-attempt"
        elif fault == "task":
            capture["trial"]["task_id"]["path"] = "/another/task"
        else:
            capture["trial"]["task_id"] = []
        write_reference(
            record,
            "harbor_trial_result",
            trial / "result.json",
            json.dumps(capture["trial"]),
        )
    elif fault == "escape":
        write_reference(
            record,
            "pi_jsonl",
            trial.parent / "other.jsonl",
            (trial / "agent/pi.jsonl").read_text(),
        )
    else:
        record["problem"] = "unrelated task"
    graph = source.information_flow(record)
    assert any(
        "native_evidence_unavailable" in diagnostic
        for diagnostic in graph["coverage"]["diagnostics"]
    )
    assert not any(node.get("kind") == "tool_call" for node in graph["nodes"])


def test_pi_duplicate_call_ids_do_not_get_fabricated_results(native_run):
    source, record, capture, trial = native_run
    assistant = next(
        row["message"]
        for row in capture["events"]
        if row["message"]["role"] == "assistant"
    )
    call = next(block for block in assistant["content"] if block["type"] == "toolCall")
    assistant["content"].append(dict(call))
    write_reference(
        record,
        "pi_jsonl",
        trial / "agent/pi.jsonl",
        "\n".join(map(json.dumps, capture["events"])),
    )
    graph = source.information_flow(record)
    assert "tool_result_without_unambiguous_call_id" in graph["coverage"]["diagnostics"]
    assert all(
        not node["outputs"]
        for node in graph["nodes"]
        if node.get("kind") == "tool_call"
    )
