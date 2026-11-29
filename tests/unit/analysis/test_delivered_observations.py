"""Recorded controller rules and one report owner for Python/export/inspection."""

import copy
import hashlib
import json
from contextlib import closing

import pytest

from alphadiana.analysis import DeliveredObservations
from alphadiana.analysis.pipeline import Analyzer
from alphadiana.results.bio.materialization import materialization_report
from alphadiana.results.bio.observations import inspect_bio_trace
from alphadiana.results.review.contracts import digest
from alphadiana.services.research.service import ResearchService


def pointer(value, name):
    return {
        "pointer": name,
        "sha256": hashlib.sha256(json.dumps(value).encode()).hexdigest(),
    }


def controller():
    initial, state = {"a": 0.0, "b": 1.0}, {"a": 2.0, "b": 3.0}
    patch = {"a": "retain_state", "b": -4.0}
    return {
        "schema_version": 1,
        "rule": "bio-state-patch.v1",
        "source": pointer("bio-state-patch.v1", "/controller/rule"),
        "initial": {"effects": initial, "source": pointer(initial, "/initial")},
        "state": {"effects": state, "source": pointer(state, "/state")},
        "patches": [{"values": patch, "source": pointer(patch, "/patches/0")}],
    }


def test_retain_state_and_numeric_override_have_distinct_recorded_lineage():
    rule = controller()
    report = materialization_report(rule, {"a": 2.0, "b": -4.0})
    assert report["lineage"] == "recorded_controller_rule"
    assert report["origins"]["a"]["kind"] == "retain_state"
    assert report["origins"]["b"]["kind"] == "numeric_patch"
    assert report["internal_model_use"] == "unverified"
    later = {"a": 0.0}
    rule["patches"].append({"values": later, "source": pointer(later, "/patches/1")})
    report = materialization_report(rule, {"a": 0.0, "b": -4.0})
    assert report["effects"]["a"] == 0 and report["origins"]["a"]["patch_index"] == 1
    assert (
        materialization_report(rule, {"a": 2.0, "b": -4.0})["lineage"] == "inconsistent"
    )
    assert materialization_report(None, {"a": 2.0, "b": 3.0})["lineage"] == "unknown"


@pytest.mark.parametrize("invalid", ["missing_state", "boolean", "nonfinite", "digest"])
def test_invalid_recorded_controller_evidence_fails(invalid):
    rule = controller()
    if invalid == "missing_state":
        rule["state"]["effects"].pop("a")
    elif invalid == "boolean":
        rule["patches"][0]["values"]["b"] = True
    elif invalid == "nonfinite":
        rule["initial"]["effects"]["b"] = float("nan")
    else:
        rule["state"]["source"]["sha256"] = "not-a-digest"
    with pytest.raises(ValueError):
        materialization_report(rule, {"a": 2.0, "b": -4.0})


def saved_trace():
    identity = {
        "task_id": "bio",
        "sample_index": 0,
        "attempt_id": "a",
        "execution_id": "e",
    }
    messages = [
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "same-text-a", "function": {"name": "query", "arguments": "{}"}}
            ],
            "content": "Query",
        },
        {
            "role": "tool",
            "tool_call_id": "same-text-a",
            "content": '{"error":"invalid_train_comparison"}',
        },
        {
            "role": "assistant",
            "content": '{"scores_patch":{"a":"retain_state","b":-4}}',
        },
    ]
    page = {
        "role": "tool",
        "tool_call_id": "same-text-a",
        "content": "Only page 1 was supplied",
    }
    trace = {
        "schema_version": 1,
        "domain": "bio",
        "identity": identity,
        "source": pointer(messages, "/native_messages"),
        "messages": messages,
        "controller": controller(),
        "exchanges": [
            {"message_index": 0, "request": {"messages": []}},
            {"message_index": 2, "request": {"messages": [page]}},
        ],
    }
    record = {
        **identity,
        "agent_name": "apollo_bio_saved",
        "problem": "Public input",
        "predicted": {"a": 2.0, "b": -4.0},
        "metadata": {"execution_id": "e"},
        "artifact_manifest": {"files": {"workflow_evidence": "trace.json"}},
    }
    return record, trace


def test_python_analysis_export_and_native_inspection_share_the_report(tmp_path):
    record, trace = saved_trace()
    path = tmp_path / "bio.jsonl"
    path.write_text(json.dumps(record) + "\n")
    evidence = tmp_path / "bio/artifacts/trace.json"
    evidence.parent.mkdir(parents=True)
    evidence.write_text(
        json.dumps({"schema_version": 1, "saved_provider_trace": trace})
    )
    expected = inspect_bio_trace(trace, record["predicted"])
    assert expected["tools"][0]["supplied"][0]["equals_native"] is False
    assert expected["materialization"]["lineage"] == "recorded_controller_rule"
    assert expected["model_patches"][0]["retain_state_count"] == 1
    analyzer = Analyzer(path, plugins=[DeliveredObservations()])
    analysis = analyzer.compute()["analyses"]["delivered_observations"]
    assert analysis["tables"]["reports"][0]["report"] == expected
    receipt = analyzer.export(tmp_path / "report", formats=("svg",))
    exported = json.loads((tmp_path / "report" / receipt["report"]).read_text())
    assert (
        exported["analyses"]["delivered_observations"]["tables"]["reports"][0]["report"]
        == expected
    )
    with closing(ResearchService(tmp_path)) as service:
        report = service.execute(
            "workflow.report",
            {"source": {"run_id": "bio", "line": 1, "sha256": digest(record)}},
        )
        assert report["report"] == expected
    broken = copy.deepcopy(trace)
    broken["messages"].append(copy.deepcopy(broken["messages"][1]))
    with pytest.raises(ValueError, match="Ambiguous"):
        inspect_bio_trace(broken, record["predicted"])
