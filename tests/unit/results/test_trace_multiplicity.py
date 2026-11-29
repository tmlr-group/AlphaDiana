"""Distinct native trajectory events remain distinct in saved results."""

import json

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.store import ResultStore
from alphadiana.results.trace import normalize_reasoning_trajectory
from alphadiana.scorer.numeric import NumericScorer


def test_result_store_preserves_calls_errors_and_repeated_messages(tmp_path):
    calls = [
        {
            "role": "assistant",
            "type": "tool_use",
            "id": call_id,
            "tool": "search",
            "input": {"q": query},
        }
        for call_id, query in [
            ("call-a", "p53"),
            ("call-b", "USP10"),
            ("call-c", "USP10"),
        ]
    ]
    results = [
        {
            "role": "tool",
            "type": "tool_result",
            "tool_use_id": call["id"],
            "content": "same result",
            "is_error": call["id"] == "call-b",
        }
        for call in calls
    ]
    messages = [
        {"role": "assistant", "content": "repeat", "thinking": thinking}
        for thinking in ["first", "second", "second"]
    ]
    trajectory = calls + results + messages
    task = BenchmarkTask("repeat", "2+2?", "4")
    response = AgentResponse(
        answer="4",
        trajectory=trajectory,
        response_json={"native_events": trajectory},
    )
    store = ResultStore(str(tmp_path), "trace")
    store.append(task, response, NumericScorer().score(task, response))

    row = store.load()[0]
    trace = json.loads(
        (store.artifacts_dir / "repeat/agent/normalized_trace.json").read_text()
    )
    assert row["trajectory"] == trace["steps"]
    assert row["reasoning_trajectory"] == trace["reasoning_steps"]
    assert [call for step in trace["steps"] for call in step.get("tool_calls", [])] == [
        {"id": "call-a", "tool": "search", "input": {"q": "p53"}},
        {"id": "call-b", "tool": "search", "input": {"q": "USP10"}},
        {"id": "call-c", "tool": "search", "input": {"q": "USP10"}},
    ]
    assert [
        result for step in trace["steps"] for result in step.get("tool_results", [])
    ] == [
        {"tool_use_id": "call-a", "content": "same result", "is_error": False},
        {"tool_use_id": "call-b", "content": "same result", "is_error": True},
        {"tool_use_id": "call-c", "content": "same result", "is_error": False},
    ]
    assert [step for step in trace["steps"] if step["type"] == "message"] == [
        {**message, "type": "message"} for message in messages
    ]
    assert [step["content"] for step in trace["reasoning_steps"]] == [
        "first",
        "second",
        "second",
    ]
    assert row["response_json"]["native_events"] == trajectory
    assert row["score"] == 1.0 and row["score_status"] == "valid_scored"


@pytest.mark.parametrize(
    "reasoning",
    [[], [{"type": "reasoning", "content": "repeat"}] * 2],
    ids=["trajectory-fallback", "explicit-reasoning"],
)
def test_reasoning_projection_preserves_repeated_entries(reasoning):
    result = normalize_reasoning_trajectory(
        reasoning, trajectory=[{"role": "assistant", "thinking": "repeat"}] * 2
    )
    assert (
        result == [{"role": "assistant", "type": "reasoning", "content": "repeat"}] * 2
    )


def test_shared_artifact_aliases_do_not_mutate_input():
    from copy import deepcopy

    from alphadiana.results.artifact_manifest import add_artifact_file_refs

    original = {"files": {"native": "run/native.json"}, "metadata": {"tags": ["raw"]}}
    before = deepcopy(original)
    merged = add_artifact_file_refs(original, trace="run/trace.json", empty="", absent=None)
    merged["metadata"]["tags"].append("projected")
    assert original == before
    assert merged["files"] == {"native": "run/native.json", "trace": "run/trace.json"}


def test_result_writer_does_not_import_provider_proxies():
    import subprocess
    import sys

    code = """
import importlib.abc
import sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith('alphadiana.harness.proxies'):
            raise AssertionError('Result metadata loaded provider transport: ' + fullname)
sys.meta_path.insert(0, Guard())
from alphadiana.results.store import ResultStore
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code], check=True, timeout=30)
