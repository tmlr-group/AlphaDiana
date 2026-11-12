"""OpenCode's JSON CLI output retains events through result persistence."""

import json

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.analysis.actions.llm_annotations import source_blocks
from alphadiana.harness.opencode.agent import OpenCodeAgent
from alphadiana.results.store import ResultStore
from alphadiana.scorer.numeric import NumericScorer


def test_cli_events_preserve_distinct_text_tool_calls_and_errors(tmp_path, monkeypatch):
    events = [
        {"type": "text", "part": {"type": "text", "id": part_id, "text": "repeat"}}
        for part_id in ("prt_a", "prt_b")
    ]
    events.extend(
        {
            "type": "tool_use",
            "part": {
                "type": "tool",
                "id": f"prt_{call_id}",
                "callID": call_id,
                "tool": "bash",
                "state": {"input": {"command": command}, "status": status, **result},
            },
        }
        for call_id, command, status, result in [
            ("call-a", "echo a", "completed", {"output": "same"}),
            ("call-b", "echo b", "error", {"error": "same"}),
        ]
    )
    events.append(
        {
            "type": "text",
            "part": {"type": "text", "id": "prt_final", "text": r"\boxed{4}"},
        }
    )
    stdout = "\n".join(json.dumps(event) for event in events)

    agent = OpenCodeAgent()
    agent.setup(
        {
            "controller_mode": "podman",
            "model": "custom/fixture",
            "api_base": "http://fixture.invalid/v1",
            "api_key": "keyless",
            "capture_logprobs": False,
        }
    )
    monkeypatch.setattr(agent, "_run_in_podman", lambda *args: (stdout, "", 0))
    task = BenchmarkTask("opencode", "2+2?", "4")
    try:
        response = agent.solve(task)
    finally:
        agent.teardown()

    store = ResultStore(str(tmp_path), "trace")
    store.append(task, response, NumericScorer().score(task, response))
    row = store.load()[0]
    trace = json.loads(
        (store.artifacts_dir / "opencode/agent/normalized_trace.json").read_text()
    )
    assert row["response_json"]["records"] == events
    assert row["score"] == 1.0
    assert [
        step["content"]
        for step in trace["steps"]
        if step["role"] == "assistant" and step["type"] == "message"
    ] == ["repeat", "repeat", r"\boxed{4}"]
    assert [call for step in trace["steps"] for call in step.get("tool_calls", [])] == [
        {"id": "call-a", "tool": "bash", "input": {"command": "echo a"}},
        {"id": "call-b", "tool": "bash", "input": {"command": "echo b"}},
    ]
    assert [
        result for step in trace["steps"] for result in step.get("tool_results", [])
    ] == [
        {"tool_use_id": "call-a", "content": "same", "is_error": False},
        {"tool_use_id": "call-b", "content": "same", "is_error": True},
    ]
    targets = [block for block in source_blocks(trace) if block["target"]]
    assert [block["kind"] for block in targets] == [
        "message",
        "message",
        "tool_call",
        "tool_call",
        "message",
    ]
