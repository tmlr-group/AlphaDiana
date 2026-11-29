import copy

import pytest

from alphadiana.results.bio.observations import inspect_bio_trace
from alphadiana.results.inspection.graph import build_information_flow, related_nodes


def fixture():
    messages = [
        {"role":"assistant","content":"same","tool_calls":[{"id":"a","function":{"name":"db","arguments":"{}"}}]},
        {"role":"tool","tool_call_id":"a","content":'{"error":"invalid_train_comparison"}'},
        {"role":"assistant","content":"same","tool_calls":[{"id":"b","function":{"name":"db","arguments":"{}"}}]},
        {"role":"tool","tool_call_id":"b","content":'{"error":"invalid_train_comparison"}'},
        {"role":"assistant","content":"final"}]
    identity = {"task_id":"bio","sample_index":0,"attempt_id":"attempt","execution_id":"execution"}
    trace = {"schema_version":1,"domain":"bio","identity":identity,
        "source":{"sha256":"a"*64,"pointer":"/cases/0"},"messages":messages,
        "exchanges":[
          {"message_index":0,"request":{"messages":[]}},
          {"message_index":2,"request":{"messages":[{"role":"tool","tool_call_id":"a","content":"page"}]}},
          {"message_index":4,"request":{"messages":[messages[3]]}}]}
    record = {**identity,"agent_name":"apollo_bio_saved","metadata":{"execution_id":"execution"},
              "predicted":{"negative":-2.0,"zero":0.0}}
    return record, {"saved_provider_trace":trace}


def test_preserves_repeated_calls_and_supplied_projection():
    record, evidence = fixture()
    original = copy.deepcopy(evidence)
    graph = build_information_flow(record,evidence)
    assert graph["coverage"]["behavior_counts"]["model_response"] == 3
    assert graph["coverage"]["behavior_counts"]["tool_call"] == 2
    nodes = {n["id"]:n for n in graph["nodes"]}
    assert nodes["provider-tool:a"]["status"] == "error"
    assert nodes["provider-tool:b"]["status"] == "error"
    projection = nodes["provider-projection:1:0"]
    assert projection["source"]["content_equal"] is False
    assert projection["source"]["projection_rule"] == "unknown"
    assert nodes["provider-projection:1:0:content"]["content"] == "page"
    assert "provider-tool:a:return" in related_nodes(graph,"provider-request:1")
    assert "provider-tool:b:return" not in related_nodes(graph,"provider-request:1")
    assert evidence == original
    assert graph["inspection"]["negative_effects"] == 1
    assert graph["inspection"]["zero_effects"] == 1
    assert graph["inspection"]["materialization"]["lineage"] == "unknown"


@pytest.mark.parametrize("field",["task_id","sample_index","attempt_id","execution_id"])
def test_wrong_identity_fails_without_bio_summary(field):
    record,evidence=fixture()
    evidence["saved_provider_trace"]["identity"][field]="wrong"
    graph=build_information_flow(record,evidence)
    assert any("identity mismatch" in gap or "execution mismatch" in gap
               for gap in graph["coverage"]["diagnostics"])
    assert "inspection" not in graph
    assert len(graph["nodes"]) == 3


def test_no_order_only_join_when_supplied_id_absent():
    record,evidence=fixture()
    evidence["saved_provider_trace"]["exchanges"][1]["request"]["messages"][0]["tool_call_id"]="missing"
    graph=build_information_flow(record,evidence)
    assert "supplied_tool_call_unmatched" in graph["coverage"]["diagnostics"]
    assert not any(n["id"]=="provider-projection:1:0" for n in graph["nodes"])


def test_unknown_status_and_ambiguous_return():
    record,evidence=fixture()
    trace=evidence["saved_provider_trace"]
    trace["messages"][1]["content"]="{}"
    report=inspect_bio_trace(trace,record["predicted"])
    assert report["tool_status"]["unknown"] == 1
    trace["messages"].append(copy.deepcopy(trace["messages"][1]))
    graph=build_information_flow(record,evidence)
    assert "inspection" not in graph
    assert any("Ambiguous saved tool return" in g for g in graph["coverage"]["diagnostics"])


def test_source_digest_format_is_required():
    record,evidence=fixture()
    evidence["saved_provider_trace"]["source"]["sha256"]="claimed"
    graph=build_information_flow(record,evidence)
    assert "inspection" not in graph
    assert any("snapshot digest" in g for g in graph["coverage"]["diagnostics"])
