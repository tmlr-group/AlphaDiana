import json
from copy import deepcopy
from pathlib import Path

import pytest

from alphadiana.results.inspection.graph import build_information_flow, related_nodes
from alphadiana.results.inspection.timing import graph_timing


def captured(name="terminal-direct-verifier"):
    return json.loads((Path(__file__).parents[2] / "fixtures" / (name + ".json")).read_text())


@pytest.mark.parametrize("name,reward", [("terminal-direct-verifier", "0"), ("terminal-openclaw-verifier", "1")])
def test_real_native_verifier_feedback_and_output_binding(name, reward):
    row = captured(name)
    before = deepcopy(row)
    graph = build_information_flow(row)
    assert row == before
    assert graph["coverage"]["behavior_counts"]["verification"] == 1
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["terminal:verification:reward"]["content"] == reward
    assert nodes["terminal:verification:log"]["content"] == row["metadata"]["test_output"]
    assert nodes["terminal:verification"]["status"] == "completed"
    assert nodes["terminal:verification"]["duration_sec"] is None
    assert nodes["terminal:runtime"]["content"]["content_version"] is None
    assert "terminal:verification" in related_nodes(graph, "output")
    assert "verified_environment_snapshot_unavailable" in graph["coverage"]["diagnostics"]


def test_captured_terminal_context_has_ten_requests_not_eleven():
    row = captured()
    graph = build_information_flow(row)
    assert graph["coverage"]["behavior_counts"]["model_request"] == 10
    assert graph["coverage"]["behavior_counts"]["model_response"] == 10
    assert "step:3:content" in related_nodes(graph, "terminal-request:4")
    assert not any(node.startswith("terminal-request:") for node in related_nodes(graph, "step:21:content", direction="downstream"))
    edge = next(e for e in graph["edges"] if e["source"] == "step:3:content" and e["target"] == "terminal-request:4")
    assert edge["derivation"] == "protocol_derived"
    assert edge["evidence"]["audited_revision"] == "d4e91e45"
    assert edge["evidence"]["native_agent_version"] == "1.0"
    response_edge = next(e for e in graph["edges"] if e["source"] == "terminal-request:4:response" and e["target"] == "step:4")
    assert response_edge["derivation"] == "protocol_derived"
    batch_edge = next(e for e in graph["edges"] if e["source"] == "step:3:commands" and e["target"] == "step:3")
    assert batch_edge["derivation"] == "protocol_derived"


@pytest.mark.parametrize("change", ["version", "context", "rounds"])
def test_unverified_terminal_protocol_does_not_guess_requests(change):
    row = captured()
    if change == "version":
        row["agent_version"] = "2.0"
    elif change == "context":
        row["request_messages"][3]["content"] = "different captured context"
    else:
        row["metadata"]["rounds_used"] = 11
    graph = build_information_flow(row)
    assert "model_request" not in graph["coverage"]["behavior_counts"]
    assert "terminal_request_context_contract_unverified" in graph["coverage"]["diagnostics"]
    assert graph["coverage"]["behavior_counts"]["tool_batch"] == 10


def test_independent_rescoring_does_not_relabel_native_verifier_reward():
    row = captured()
    row["rescoring"] = {"source": "different judge"}
    row["predicted"] = "replacement prediction"
    graph = build_information_flow(row)
    assert "terminal:verification" not in related_nodes(graph, "output")
    assert "native_verifier_reward_not_bound_to_current_prediction" in graph["coverage"]["diagnostics"]


def test_missing_reward_and_external_paths_do_not_invent_feedback(tmp_path):
    row = captured()
    row["metadata"].update(verifier_reward_observed=False, reward_path=str(tmp_path / "missing"))
    graph = build_information_flow(row)
    assert not any(n["kind"] == "verification_reward" for n in graph["nodes"])
    assert "native_verifier_reward_unavailable" in graph["coverage"]["diagnostics"]
    assert "terminal:verification" not in related_nodes(graph, "output")


def test_timing_does_not_treat_protocol_derived_links_as_observed_dependencies():
    graph = {"nodes": [{"id": name, "type": "behavior", "kind": "model_request", "label": name, "duration_sec": 2} for name in ["a", "b"]],
             "edges": [{"source": "a", "target": "b", "kind": "control", "derivation": "protocol_derived"}]}
    assert graph_timing(graph)["observed_dependency_path_sec"] == 2


def test_invalid_verifier_projection_keeps_basic_graph_and_authoritative_result():
    row = captured()
    row["metadata"]["container_id"] = float("nan")
    graph = build_information_flow(row)
    assert row["predicted"] == "0" and row["correct"] is False
    assert graph["coverage"]["behavior_counts"]["model_response"] == 10
    assert "verification" not in graph["coverage"]["behavior_counts"]
    assert any(g.startswith("verification_projection_failed:") for g in graph["coverage"]["diagnostics"])
    json.dumps(graph, allow_nan=False)
