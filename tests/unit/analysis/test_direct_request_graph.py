import json
from copy import deepcopy
from pathlib import Path

from alphadiana.results.inspection.graph import build_information_flow, related_nodes


def captured():
    return json.loads((Path(__file__).parents[2] / "fixtures/direct-llm-reasoning.json").read_text())


def reasoning_nodes(graph):
    return [n for n in graph["nodes"] if n.get("kind") == "reasoning"]


def test_captured_single_request_context_and_reasoning_are_linked():
    row = captured()
    before = deepcopy(row)
    graph = build_information_flow(row)
    assert row == before
    assert graph["coverage"]["behavior_counts"]["model_request"] == 1
    assert graph["coverage"]["behavior_counts"]["model_response"] == 1
    assert graph["coverage"]["diagnostics"] == []
    reasoning = reasoning_nodes(graph)
    assert len(reasoning) == 1
    assert reasoning[0]["content"] == row["reasoning_trajectory"][0]["content"]
    upstream = related_nodes(graph, reasoning[0]["id"])
    assert "direct-request:0" in upstream
    assert "step:2" in upstream
    assert all(f"request-message:{i}" in upstream for i in range(len(row["request_messages"])))
    assert graph["timing"]["critical_path_sec"] is None


def test_repeated_response_content_does_not_guess_attribution():
    row = captured()
    row["trajectory"].append(deepcopy(row["trajectory"][-1]))
    graph = build_information_flow(row)
    assert "direct_response_without_unambiguous_trace_identity" in graph["coverage"]["diagnostics"]
    assert "step:2" not in related_nodes(graph, "direct-request:0", direction="downstream")
    assert len(reasoning_nodes(graph)) == 2


def test_other_harness_history_is_not_reinterpreted_as_one_request():
    row = captured()
    row["agent_name"] = "future_harness"
    graph = build_information_flow(row)
    assert "model_request" not in graph["coverage"]["behavior_counts"]
    assert len(reasoning_nodes(graph)) == 1


def test_missing_response_does_not_manufacture_completed_request():
    row = captured()
    row.pop("response_json")
    graph = build_information_flow(row)
    assert "model_request" not in graph["coverage"]["behavior_counts"]
    assert len(reasoning_nodes(graph)) == 1


def test_unmatched_retained_reasoning_is_not_silently_dropped():
    row = captured()
    row["trajectory"][-1].pop("thinking")
    row["reasoning_trajectory"].append({"role": "assistant", "type": "reasoning", "content": "another observed record"})
    graph = build_information_flow(row)
    assert "retained_reasoning_not_uniquely_bound_to_response" in graph["coverage"]["diagnostics"]
    assert len(reasoning_nodes(graph)) == 2


def test_nonthinking_response_does_not_create_reasoning():
    row = captured()
    row["reasoning_trajectory"] = []
    row["trajectory"][-1].pop("thinking")
    row["response_json"]["choices"][0]["message"].pop("reasoning_content")
    graph = build_information_flow(row)
    assert reasoning_nodes(graph) == []
    assert graph["coverage"]["behavior_counts"]["model_request"] == 1


def test_raw_evidence_and_normalized_record_both_bind_without_mutation():
    row = captured()
    path = Path(__file__).parents[2] / "fixtures/direct-llm-reasoning-evidence.json"
    evidence = json.loads(path.read_text())
    before = deepcopy(evidence)
    graph = build_information_flow(row, evidence)
    assert evidence == before
    assert graph["coverage"]["diagnostics"] == []
    assert graph["coverage"]["behavior_counts"]["model_request"] == 1
    reasoning = reasoning_nodes(graph)
    assert len(reasoning) == 1
    assert reasoning[0]["content"] == evidence["trajectory"][-1]["thinking"]
    assert "direct-request:0" in related_nodes(graph, reasoning[0]["id"])
