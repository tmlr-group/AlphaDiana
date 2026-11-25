"""OpenCode's JSON CLI output retains events through result persistence."""

import json
import pickle
from importlib import import_module
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory

import pytest

from alphadiana.analysis.actions.llm_annotations import source_blocks
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.terminal_bench2.scorer import TerminalBench2Scorer
from alphadiana.harness.environments.terminal_bench2 import (
    LocalCommandResult,
    TerminalBench2RuntimeContext,
    VerifierResult,
)
from alphadiana.harness.opencode.agent import OpenCodeAgent
from alphadiana.harness.opencode.terminal import TerminalBench2OpenCodeAgent
from alphadiana.harness.swebench_docker import agent as swebench_docker
from alphadiana.harness.swebench_docker.agent import SWEBenchDockerAgent
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.scorer.numeric import NumericScorer


def test_swebench_docker_legacy_agent_and_packaged_launch_assets():
    historical_path = "alphadiana.harness.container_patch.agent"
    assert import_module(historical_path) is swebench_docker
    reference = f"c{historical_path}\nSWEBenchDockerAgent\n.".encode()
    assert pickle.loads(reference) is SWEBenchDockerAgent

    for name in (
        "openclaw.json",
        "opencode.json.template",
        "run_openclaw.sh",
        "run_opencode.sh",
        "run_zeroclaw.sh",
        "zeroclaw.toml.template",
    ):
        assert (swebench_docker._ASSET_ROOT / name).is_file()


def _solve_cli(stdout, task, monkeypatch):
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
    try:
        return agent.solve(task)
    finally:
        agent.teardown()


def _persist(tmp_path, task, response, score):
    store = ResultStore(str(tmp_path), "trace")
    store.append(task, response, score)
    trace = json.loads(
        (store.artifacts_dir / task.task_id / "agent/normalized_trace.json").read_text()
    )
    return store.load()[0], trace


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

    task = BenchmarkTask("opencode", "2+2?", "4")
    response = _solve_cli(stdout, task, monkeypatch)
    row, trace = _persist(
        tmp_path, task, response, NumericScorer().score(task, response)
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


def test_mixed_stdout_preserves_plain_text_in_source_order(tmp_path, monkeypatch):
    first = {
        "type": "text",
        "part": {"type": "text", "text": "Checking the arithmetic"},
    }
    second = {"type": "text", "part": {"type": "text", "text": "Check complete"}}
    stdout = "\n".join(
        [json.dumps(first), "Computed 2 + 2", json.dumps(second), r"\boxed{4}"]
    )
    task = BenchmarkTask("mixed", "2+2?", "4")
    response = _solve_cli(stdout, task, monkeypatch)
    row, trace = _persist(
        tmp_path, task, response, NumericScorer().score(task, response)
    )
    assert row["score"] == 1.0
    assert row["response_json"]["records"] == [first, second]
    assert [
        step["content"] for step in trace["steps"] if step["role"] == "assistant"
    ] == [
        "Checking the arithmetic",
        "Computed 2 + 2",
        "Check complete",
        r"\boxed{4}",
    ]


@pytest.mark.parametrize("source", ["stdout", "session", "repeated-shared"])
def test_terminal_opencode_preserves_stdout_order_and_session_evidence(
    tmp_path, monkeypatch, source
):
    def event(part_id, text):
        return {
            "type": "text",
            "sessionID": "ses_fixture",
            "timestamp": 1,
            "part": {
                "type": "text",
                "id": part_id,
                "sessionID": "ses_fixture",
                "messageID": "msg_fixture",
                "text": text,
            },
        }

    first, second = event("prt_a", "first"), event("prt_b", "second")
    stdout_lines = [
        json.dumps(first),
        "plain-between",
        json.dumps(second),
        "plain-final",
    ]
    session_records = [
        {**first, "timestamp": 2},
        event("prt_distinct", "first"),
        event("prt_a", "updated first"),
        {**second, "timestamp": 3},
        event("prt_tail", "session tail"),
    ]
    if source == "repeated-shared":
        repeated = event("prt_replay", "repeated part")
        stdout_lines.insert(0, json.dumps(repeated))
        stdout_lines.insert(-1, json.dumps({**repeated, "timestamp": 4}))
        session_records[-1:-1] = [
            event("prt_between", "before second occurrence"),
            {**repeated, "timestamp": 5},
        ]
    stdout = "\n".join([*stdout_lines, ""])
    separate_session = source != "stdout"
    session = "# file: /fixture/session.jsonl\n" + "".join(
        json.dumps(record) + "\n" for record in session_records
    )
    task = BenchmarkTask("tb2_fixture", "Solve the task.", "1")
    agent = TerminalBench2OpenCodeAgent()
    agent.setup(
        {
            "container_engine": "podman",
            "model_name": "fixture",
            "api_base": "http://fixture.invalid/v1",
            "api_key": "keyless",
            "capture_logprobs": False,
            "logs_base_dir": str(tmp_path / "verifier"),
        }
    )
    temporary = TemporaryDirectory(dir=tmp_path)
    with temporary as workdir:
        runtime = TerminalBench2RuntimeContext(
            task=task,
            docker_image="fixture-image",
            container_id="fixture-container",
            logs_dir=tmp_path / "verifier",
            workdir=Path(workdir),
            helper_paths={},
            _tempdir=temporary,
            container_engine="podman",
        )

        def container_exec(container, command, **kwargs):
            assert container == "fixture-container"
            if "find " in command:
                return LocalCommandResult(stdout=session if separate_session else "")
            assert "opencode" in command and "--format json" in command
            return LocalCommandResult(stdout=stdout)

        monkeypatch.setattr(
            agent, "_prepare_incontainer_runtime", lambda *a, **kw: (runtime, {})
        )
        monkeypatch.setattr(
            agent, "_detect_container_workspace", lambda container: "/app"
        )
        monkeypatch.setattr(agent, "_stage_file_into_container", lambda *a, **kw: None)
        monkeypatch.setattr(agent, "_docker_exec_capture", container_exec)
        monkeypatch.setattr(agent, "_cleanup_runtime", lambda runtime: None)
        monkeypatch.setattr(
            agent,
            "_run_verifier_and_read_reward",
            lambda *a, **kw: VerifierResult("fixture verified", "1", "ok", "", ""),
        )
        response = agent.solve(task)

    row, trace = _persist(
        tmp_path, task, response, TerminalBench2Scorer().score(task, response)
    )
    assert response.answer == "1"
    assert row["score"] == 1.0 and row["score_status"] == "valid_scored"
    assert row["response_json"]["records"] == (
        session_records if separate_session else [first, second]
    )
    artifacts = Artifacts(tmp_path / "trace.jsonl")
    assert artifacts.file(row, "response_stream").read_text() == stdout
    assert artifacts.file(row, "session_trace").read_text() == (
        session
        if separate_session
        else "".join(json.dumps(event) + "\n" for event in (first, second))
    )
    expected = ["first", "plain-between"]
    if separate_session:
        expected += ["first", "updated first"]
    expected += ["second", "plain-final"]
    if separate_session:
        expected += ["session tail"]
    if source == "repeated-shared":
        expected = [
            "repeated part",
            "first",
            "plain-between",
            "first",
            "updated first",
            "second",
            "before second occurrence",
            "repeated part",
            "plain-final",
            "session tail",
        ]
    assert [
        step["content"] for step in trace["steps"] if step["role"] == "assistant"
    ] == expected


def test_container_patch_opencode_preserves_structured_tool_evidence(
    tmp_path, monkeypatch
):
    events = [
        {"type": "text", "part": {"type": "text", "id": part_id, "text": "retry"}}
        for part_id in ("prt_a", "prt_b")
    ]
    events.append(
        {
            "type": "tool_use",
            "part": {
                "type": "tool",
                "tool": "bash",
                "callID": "call-1",
                "state": {
                    "status": "error",
                    "input": {"command": "test -f marker"},
                    "error": "fixture error",
                },
            },
        }
    )
    stdout = "\n".join(json.dumps(event) for event in events) + "\n"
    patch = "--- a/demo.py\n+++ b/demo.py\n@@ -1 +1 @@\n-old\n+new"
    agent = SWEBenchDockerAgent()
    agent.setup(
        {
            "agent_type": "opencode",
            "image": "fixture-image",
            "output_dir": str(tmp_path / "native"),
            "model": "fixture",
            "api_base": "http://fixture.invalid/v1",
            "api_key": "keyless",
            "capture_logprobs": False,
            "env": {"OPENCODE_STRATEGY_SEQUENCE": "edit_first"},
        }
    )

    def copy_artifacts(container_id, source, destination):
        assert container_id == "fixture-container" and source.endswith("/artifacts/.")
        root = Path(destination)
        (root / "opencode_output.jsonl").write_text(stdout)
        (root / "patch.diff").write_text(patch)

    monkeypatch.setattr(agent, "_prepare_runtime_image", lambda image: (image, {}))
    monkeypatch.setattr(agent, "_docker_pull", lambda image: None)
    monkeypatch.setattr(agent, "_docker_create", lambda image: "fixture-container")
    monkeypatch.setattr(agent, "_docker_start", lambda container: None)
    monkeypatch.setattr(agent, "_docker_stop", lambda container: None)
    monkeypatch.setattr(agent, "_docker_rm", lambda container: None)
    monkeypatch.setattr(agent, "_detect_repo_root", lambda container: "/repo")
    monkeypatch.setattr(agent, "_docker_cp_to", lambda *args: None)
    monkeypatch.setattr(agent, "_docker_cp_from", copy_artifacts)
    monkeypatch.setattr(
        agent,
        "_docker_exec",
        lambda container, args, **kwargs: CompletedProcess(args, 0, "", ""),
    )

    task = BenchmarkTask(
        "swe-fixture", "Change old to new.", {"patch": patch, "base_commit": "fixture"}
    )
    response = agent.solve(task)
    assert response.answer == patch
    score = ScoreResult(
        correct=True, score=1.0, expected=patch, predicted=response.answer
    )
    row, trace = _persist(tmp_path / "results", task, response, score)
    assert row["score"] == 1.0
    assert row["response_json"]["records"] == events
    assert (
        response.workspace_file_contents[
            "/swebench_agent/opencode/opencode_output.jsonl"
        ]
        == stdout
    )
    assert [
        step["content"]
        for step in trace["steps"]
        if step["type"] == "message" and step["role"] == "assistant"
    ] == [
        "retry",
        "retry",
    ]
    assert [call for step in trace["steps"] for call in step.get("tool_calls", [])] == [
        {"id": "call-1", "tool": "bash", "input": {"command": "test -f marker"}}
    ]
    assert [
        result for step in trace["steps"] for result in step.get("tool_results", [])
    ] == [{"tool_use_id": "call-1", "content": "fixture error", "is_error": True}]
