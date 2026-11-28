"""General RoboDojo baselines: Diana's Pi drives a served Apollo episode.

The Apollo worker, Pi process and MCP session are constructed fakes here; the
served Environment and its stdio relay are exercised end to end in AlphaApollo's
``tests/integration/workflows/test_robotics_served_agent.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.pi import tool_session as tool_session_module
from alphadiana.harness.pi.version import pinned_pi_version
from alphadiana.integrations.apollo import robot_pi
from alphadiana.integrations.apollo import robotics as adapter
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator

served = pytest.importorskip("alphaapollo.reasoning.agents.external.agents.served")

_PROMPT = "Stack the three blocks into a tower."


def _settings(tmp_path, mode="llm-tools"):
    recipe = tmp_path / "case.yaml"
    recipe.write_text("# constructed recipe\n")
    # A pinned Pi install: the executable lives inside its npm package.
    package = tmp_path / "pi/node_modules/@earendil-works/pi-coding-agent"
    (package / "dist").mkdir(parents=True, exist_ok=True)
    (package / "package.json").write_text(
        json.dumps(
            {"name": "@earendil-works/pi-coding-agent", "version": pinned_pi_version()}
        )
    )
    pi_bin = package / "dist" / "cli.js"
    pi_bin.write_text(f"#!/bin/sh\necho {pinned_pi_version()}\n")
    pi_bin.chmod(0o755)
    pi = {
        "model": "qwen3.8-27b-fp8",
        "api_base": "http://127.0.0.1:19400/v1",
        "api_key": "sk-test-secret-value",
        "reasoning": "medium",
        "system_prompt": "You control a robot.",
    }
    process_root = tmp_path / "pi-root"
    process_root.mkdir(mode=0o700, exist_ok=True)
    if mode == "pi-coding":
        pi["image"] = "sha256:" + "a" * 64  # coding tools run only inside Podman
    else:
        pi.update(
            {
                "runtime": "process",
                "pi_bin": str(pi_bin),
                "process_root": str(process_root),
            }
        )
    return {
        "python_executable": sys.executable,
        "config_paths": {"robodojo-task": str(recipe)},
        "timeout": 30,
        "endpoint_timeout": 10,
        "mode": mode,
        "pi": pi,
    }


def _publish(directory, text):
    """Write the endpoint atomically, as Apollo's served session does."""
    temporary = directory / ".endpoint.tmp"
    temporary.write_text(text)
    os.replace(temporary, directory / served.ENDPOINT_FILE)


def _task(tmp_path):
    return BenchmarkTask(
        task_id="robodojo-task",
        problem="Execute RoboDojo task build_tower with layout group 1.",
        ground_truth=True,
        metadata={
            "robotics": {"benchmark": "robodojo", "case": {"layout_id": 1}},
            "execution_id": "b" * 32,
            "_lifecycle_path": str(tmp_path / "run/lifecycle/task.jsonl"),
        },
    )


class _Session:
    """Stands in for the MCP task session; records what Diana asked of it."""

    created: list = []

    def __init__(
        self, config, *, task_id, tool_ids, local, remaining_timeout, isolated=False
    ):
        self.config, self.tool_ids, self.local = config, tool_ids, local
        self.isolated = isolated
        self.remaining_timeout = remaining_timeout
        _Session.created.append(self)
        self.credentials = ("session-key",)

    def stage(self, public):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_if_failed(self, *, require_ready=False):
        return None

    def receipt(self):
        return {"tool_ids": list(self.tool_ids), "calls": []}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """Fake worker that serves an endpoint, then waits for Diana's stop report."""

    state = SimpleNamespace(
        tools=list(robot_pi.GENERAL_ROBOT_TOOLS), pi_tasks=[], workers=[]
    )
    _Session.created = []

    def run_native(argv, *, cwd, env, log, timeout, **_):
        request = json.loads(Path(argv[-1]).read_text())
        directory = Path(env[served.SERVED_AGENT_DIR_ENV])
        state.workers.append({"env": env, "request": request})
        _publish(
            directory,
            json.dumps(
                {
                    "schema": served.SERVED_SCHEMA,
                    "task_id": "apollo-task",
                    "environment_socket": "/unused",
                    "events_path": str(directory / served.EVENTS_FILE),
                    "tools": state.tools,
                    "prompt": _PROMPT,
                    "initial_images": 3,
                    "deadline_unix": time.time() + 6000,
                }
            ),
        )
        deadline = time.monotonic() + 10
        while not (directory / served.DONE_FILE).exists():
            assert time.monotonic() < deadline, "Diana never reported the agent stop"
            time.sleep(0.01)
        state.report = json.loads((directory / served.DONE_FILE).read_text())
        root = Path(request["output_root"])
        root.mkdir()
        (root / "episode_plan.json").write_text("constructed fixture")

    projection = SimpleNamespace(
        correct=False,
        episode_id="ep",
        terminal_reason="driver_stop:completed",
        policy_steps=4,
    )
    record = SimpleNamespace(metrics_evidence_status="incomplete")
    readback = SimpleNamespace(projection=projection, record=record)

    def verified(task, root, *, driver):
        assert driver == "agent"
        return readback, "f" * 64

    def pi_solve(self, task, sandbox=None, *, tool_session=None, started=None, allow_empty_stop=False):
        state.pi_tasks.append((task, self.config, tool_session))
        if getattr(state, "pi_failure", None):
            raise state.pi_failure
        # Like the bridge: report the input modalities of Pi's model entry.
        model_input = getattr(state, "bridge_input", None) or self.config.get(
            "input_modalities", ["text"]
        )
        return AgentResponse(
            answer="I stacked them.",
            finish_reason="stop",
            trajectory=[{"t": 1}],
            response_json={
                "model_input": model_input,
                # Like the bridge: the retry policy Pi ran with and its retries.
                "retry_policy": getattr(state, "bridge_retry", None)
                if hasattr(state, "bridge_retry")
                else {
                    "maxRetries": self.config["transient_retry"]["max_retries"],
                    "baseDelayMs": self.config["transient_retry"]["base_delay_s"]
                    * 1000,
                },
                "transient_retries": [
                    {
                        "type": "auto_retry_start",
                        "attempt": 1,
                        "delayMs": 5000,
                        "errorMessage": "502 Bad Gateway",
                    },
                    {"type": "auto_retry_end", "success": True, "attempt": 1},
                ],
            },
        )

    monkeypatch.setattr(adapter, "run_native", run_native)
    monkeypatch.setattr(adapter, "verified_episode", verified)
    monkeypatch.setattr(
        adapter, "expected_episode", lambda task: {"benchmark": "robodojo"}
    )
    monkeypatch.setattr(tool_session_module, "TaskToolSession", _Session)
    from alphadiana.harness._native import invocation
    from alphadiana.harness.pi.agent import PiAgent

    state.native_solve = PiAgent._solve
    monkeypatch.setattr(PiAgent, "_solve", pi_solve)
    monkeypatch.setattr(
        invocation,
        "PodmanCLI",
        lambda: SimpleNamespace(rootless=lambda: True, image_exists=lambda image: True),
    )
    return state


@pytest.mark.parametrize("mode", sorted(robot_pi.MODES))
def test_pi_sees_only_the_public_instruction_and_generic_tools(tmp_path, harness, mode):
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path, mode))
    response = agent.solve(_task(tmp_path))

    task, pi_config, session = harness.pi_tasks[0]
    assert task.problem == _PROMPT
    assert task.ground_truth is None and "robotics" not in task.metadata
    assert "layout group" not in json.dumps(task.metadata) + task.problem
    assert session.tool_ids == list(robot_pi.GENERAL_ROBOT_TOOLS)
    assert pi_config["tool_session"]["native_tools"] == list(robot_pi.MODES[mode])
    assert pi_config["tool_session"]["image_history_messages"] == 4
    assert pi_config["input_modalities"] == ["text", "image"]
    # pi-coding runs without network: the host proxies the unchanged endpoint.
    assert pi_config["api_base"] == "http://127.0.0.1:19400/v1"
    assert pi_config.get("network_isolation", False) is (mode == "pi-coding")
    assert session.isolated is (mode == "pi-coding")
    assert pi_config["transient_retry"] == {
        "max_retries": 3,
        "base_delay_s": 5,
        "max_delay_s": 30,
    }
    retries = response.metadata["pi"]["transient_retries"]
    assert [r["type"] for r in retries] == ["auto_retry_start", "auto_retry_end"]
    assert retries[0]["errorMessage"] == "502 Bad Gateway"
    # The served Environment's clock bounds Pi, not Diana's process bound.
    assert 6000 < pi_config["timeout"] <= 6061
    assert harness.report["termination_reason"] == "final"
    assert harness.report["agent"]["mode"] == mode
    env = harness.workers[0]["env"]
    assert env["ALPHAAPOLLO_SERVED_MODEL_LABEL"] == f"diana-pi:{mode}:qwen3.8-27b-fp8"
    assert os.stat(env[served.SERVED_AGENT_DIR_ENV]).st_mode & 0o777 == 0o700
    assert response.answer is False and response.trajectory == [{"t": 1}]
    assert "sk-test-secret-value" not in json.dumps(response.metadata)
    scored = adapter.ApolloRoboticsScorer().score(_task(tmp_path), response)
    assert scored.score == 0


def test_both_modes_serve_identical_robot_tools(tmp_path):
    coding = robot_pi.tool_session_settings(
        _settings(tmp_path, "pi-coding"), Path("/d")
    )
    tools = robot_pi.tool_session_settings(_settings(tmp_path, "llm-tools"), Path("/d"))
    assert coding["server"] == tools["server"]
    assert coding["tool_ids"] == tools["tool_ids"] == list(robot_pi.GENERAL_ROBOT_TOOLS)
    assert tools["native_tools"] == [] and coding["native_tools"] == [
        "read",
        "bash",
        "edit",
        "write",
    ]
    assert "--tools" in tools["server"]["args"]
    served_tools = tools["server"]["args"][tools["server"]["args"].index("--tools") + 1]
    assert served_tools.split(",") == list(robot_pi.GENERAL_ROBOT_TOOLS)
    for banned in ("vla_act", "move_to", "grasp_plan", "locate", "back_project", "act"):
        assert banned not in served_tools.split(",")


def test_recipe_granting_other_tools_fails_before_pi_starts(tmp_path, harness):
    harness.tools = [*robot_pi.GENERAL_ROBOT_TOOLS, "vla_act"]
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    with pytest.raises(
        adapter.ApolloRoboticsExecutionError, match="general robot interface"
    ):
        agent.solve(_task(tmp_path))
    assert harness.pi_tasks == []
    assert harness.report["termination_reason"] == "external_error"


def test_an_episode_pi_never_ran_is_never_a_baseline_result(
    tmp_path, harness, monkeypatch
):
    # A non-served recipe: Apollo runs its own agent, exits cleanly, publishes
    # no endpoint and leaves VALID successful evidence.
    def run_native(argv, *, cwd, env, log, timeout, **_):
        request = json.loads(Path(argv[-1]).read_text())
        Path(request["output_root"]).mkdir()

    monkeypatch.setattr(adapter, "run_native", run_native)
    adapter.verified_episode(None, None, driver="agent")[0].projection.correct = True
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    with pytest.raises(
        adapter.ApolloRoboticsExecutionError, match="without publishing a served endpoint"
    ) as caught:
        agent.solve(_task(tmp_path))
    assert harness.pi_tasks == []
    partial = caught.value.partial_response
    assert partial.answer is None
    assert partial.metadata["robotics_outcome"] == "infra_invalid"
    assert partial.metadata["infra_reason"] == "served_endpoint_missing"
    assert adapter.unscored_score(partial).score is None


@pytest.mark.parametrize("agents", [{"robot_agent": "pi"}, {}])
def test_reportable_gate_refuses_a_recipe_without_the_served_agent(
    tmp_path, monkeypatch, agents
):
    from alphadiana.harness.apollo.robotics import gate as robotics_gate

    settings = _settings(tmp_path)
    path = settings["config_paths"]["robodojo-task"]
    runtimes = {name: {"type": "external", "agent": a} for name, a in agents.items()}
    monkeypatch.setattr(
        robotics_gate,
        "reportable_provenance",
        lambda config, **_: {"recipes": {path: {"runtimes": runtimes}}},
    )
    with pytest.raises(ValueError, match="requires the served agent runtime"):
        robot_pi.ApolloRobotPiAgent().setup({**settings, "reportable": True})


def test_pi_failure_is_a_runtime_error_not_a_measured_failure(tmp_path, harness):
    harness.pi_failure = RuntimeError("provider unavailable")
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    with pytest.raises(
        adapter.ApolloRoboticsExecutionError, match="Pi failed"
    ) as caught:
        agent.solve(_task(tmp_path))
    assert harness.report["termination_reason"] == "external_error"
    partial = caught.value.partial_response
    assert partial.answer is None
    assert partial.metadata["robotics_outcome"] == "infra_invalid"
    assert partial.metadata["infra_reason"] == "agent_failed"
    assert adapter.unscored_score(partial).score is None


@pytest.mark.parametrize(
    "change, message",
    [
        ({"mode": "vla"}, "mode must be one of"),
        ({"pi": {"tool_session": {}}}, "may not declare tool_session"),
        ({"tool_session": {"server": {}}}, "overrides must be among"),
        ({"extra": 1}, "requires python_executable"),
        ({"gpu_slots": {"gpus": [0]}}, "gpu_slots"),
        ({"pi": {"model": "m", "input_modalities": ["text"]}}, "must include 'image'"),
    ],
)
def test_invalid_baseline_settings_are_refused(tmp_path, change, message):
    settings = {**_settings(tmp_path), **change}
    with pytest.raises(ValueError, match=message):
        robot_pi.validate_robot_pi_config(settings)


def test_coding_tools_require_podman_isolation(tmp_path):
    from alphadiana.harness._native.configuration import validate_config

    settings = _settings(tmp_path, "pi-coding")
    process = _settings(tmp_path, "llm-tools")["pi"]
    pi = {
        **process,
        "tool_session": robot_pi.tool_session_settings(settings, Path("/d")),
    }
    with pytest.raises(ValueError, match="native_tools require the Pi Podman runtime"):
        validate_config(pi, harness="pi", check_candidate=False)


def test_tool_session_native_tool_and_receipt_options_are_validated():
    from alphadiana.harness.pi.tool_session import validate_tool_session

    base = {"server": {"command": sys.executable}, "tool_ids": ["control_arm"]}
    validate_tool_session(
        {
            **base,
            "native_tools": ["bash"],
            "image_history_messages": 4,
            "receipt_results": "digest",
        }
    )
    for bad, message in (
        ({"native_tools": ["browser"]}, "native_tools"),
        ({"native_tools": ["bash", "bash"]}, "native_tools"),
        ({"tool_ids": ["bash"], "native_tools": ["bash"]}, "built-in tool names"),
        ({"image_history_messages": 0}, "image_history_messages"),
        ({"receipt_results": "none"}, "receipt_results"),
    ):
        with pytest.raises(ValueError, match=message):
            validate_tool_session({**base, **bad})


def test_validator_pairs_the_baseline_with_verified_apollo_evidence(tmp_path):
    config = ExperimentConfig(
        agent_name="apollo_robot_pi",
        agent_version="general-baseline.v1",
        agent_config=_settings(tmp_path),
        benchmark_name="robodojo",
        benchmark_config={},
        scorer_name="apollo_robotics_episode",
        redo_all=True,
        task_retries=0,
        output_dir=str(tmp_path / "results"),
    )
    assert ConfigValidator().validate(config) == []
    config.scorer_name = "native_episode"
    assert any(
        "apollo_robotics_episode" in e for e in ConfigValidator().validate(config)
    )


def test_gpu_slots_run_concurrent_served_episodes_on_their_own_gpu(
    tmp_path, harness, monkeypatch
):
    from alphadiana.harness.apollo.robotics import slots as robotics_slots

    # This host may already use the fixture's worker ports; the probe is not under test.
    monkeypatch.setattr(robotics_slots, "port_free", lambda port: True)
    settings = {
        **_settings(tmp_path),
        "gpu_slots": {
            "gpus": [3],
            "per_gpu": 2,
            "worker_port_base": 19200,
            "stagger_s": 0,
            # A private ledger: the host-wide default would pace this test by
            # earlier starts, exactly as it paces real simulators.
            "ledger_dir": str(tmp_path / "slots"),
        },
    }
    config = ExperimentConfig(
        agent_name="apollo_robot_pi",
        agent_version="general-baseline.v1",
        agent_config=settings,
        benchmark_name="robodojo",
        benchmark_config={},
        scorer_name="apollo_robotics_episode",
        redo_all=True,
        task_retries=0,
        max_concurrent=2,
        output_dir=str(tmp_path / "results"),
    )
    assert ConfigValidator().validate(config) == []
    config.max_concurrent = 3
    assert any("GPU slots" in e for e in ConfigValidator().validate(config))
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(settings)
    response = agent.solve(_task(tmp_path))
    worker = harness.workers[0]
    assert worker["env"]["ROBODOJO_GPU"] == "3"
    assert (
        worker["request"]["slot"]["gpu"] == 3
        and worker["request"]["concurrent"] is True
    )
    assert response.metadata["robotics_slot"]["worker_port"] in (19200, 19201)


def test_text_only_model_entry_is_never_scored(tmp_path, harness):
    # A stale Pi bridge ignores input_modalities and drops every camera image.
    harness.bridge_input = ["text"]
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    with pytest.raises(
        adapter.ApolloRoboticsExecutionError, match="camera images"
    ) as caught:
        agent.solve(_task(tmp_path))
    partial = caught.value.partial_response
    assert partial.metadata["infra_reason"] == "agent_model_text_only"
    assert harness.report["termination_reason"] == "external_error"


def test_early_protocol_stop_is_a_valid_failure_in_the_success_rate(tmp_path, harness):
    # Apollo scored the agent's early stop from the native state (native_stopped):
    # the projection is VALID with correct=False, as the fixture's readback says.
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    response = agent.solve(_task(tmp_path))
    assert response.metadata["robotics_outcome"] == "valid"
    assert response.metadata["pi"]["continue_nudges"] == 0
    scored = adapter.ApolloRoboticsScorer().score(_task(tmp_path), response)
    assert scored.correct is False and scored.score == 0
    record = {
        "task_id": "robodojo-task",
        "correct": scored.correct,
        "metadata": response.metadata,
    }
    summary = adapter.robotics_summary([record])["primary"]
    assert summary["valid"] == 1 and summary["successes"] == 0
    assert summary["success_rate"] == 0.0


def test_process_pi_must_be_the_pinned_version(tmp_path, harness):
    settings = _settings(tmp_path)
    Path(settings["pi"]["pi_bin"]).write_text("#!/bin/sh\necho 0.85.1\n")
    with pytest.raises(ValueError, match=f"Diana pins Pi {pinned_pi_version()}"):
        robot_pi.ApolloRobotPiAgent().setup(settings)
    Path(settings["pi"]["pi_bin"]).write_text(
        f"#!/bin/sh\necho {pinned_pi_version()}\n"
    )
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(settings)
    response = agent.solve(_task(tmp_path))
    assert response.metadata["general_baseline"]["pi"] == {
        "runtime": "process",
        "version": pinned_pi_version(),
    }


def test_pinned_pi_version_is_the_image_lock():
    import json
    from importlib.resources import files

    lock = files("alphadiana.harness._native").joinpath("deploy/package-lock.json")
    packages = json.loads(lock.read_text())["packages"]
    agent = packages["node_modules/@earendil-works/pi-coding-agent"]
    assert pinned_pi_version() == agent["version"]


@pytest.mark.parametrize("cause", ["diana_timeout", "runner_terminated"])
def test_termination_with_pi_running_stops_worker_and_pi(
    tmp_path, harness, monkeypatch, cause
):
    """A deadline or a runner SIGTERM reaches the worker and the running Pi."""
    import subprocess
    import threading

    pi_running, pi_stopped = threading.Event(), threading.Event()
    seen = {}

    def run_native(
        argv, *, cwd, env, log, timeout, on_start=None, on_terminate=None, **_
    ):
        directory = Path(env[served.SERVED_AGENT_DIR_ENV])
        _publish(
            directory,
            json.dumps(
                {
                    "schema": served.SERVED_SCHEMA,
                    "task_id": "apollo-task",
                    "environment_socket": "/unused",
                    "events_path": str(directory / served.EVENTS_FILE),
                    "tools": list(robot_pi.GENERAL_ROBOT_TOOLS),
                    "prompt": _PROMPT,
                    "initial_images": 3,
                    "deadline_unix": time.time() + 6000,
                }
            ),
        )
        seen["served"] = directory
        # A real process group stands in for the rd-sim worker.
        worker = subprocess.Popen(["sleep", "60"], start_new_session=True)
        seen["worker"] = worker
        on_start(worker)
        assert pi_running.wait(10)
        if cause == "diana_timeout":
            on_terminate(worker)  # run_native's deadline step
            raise subprocess.TimeoutExpired(argv, timeout)
        # What the Runner's SIGTERM handler calls: it must not block.
        began = time.monotonic()
        agent.begin_termination()
        seen["begin_s"] = time.monotonic() - began
        seen["pi_stopped_by_begin"] = pi_stopped.wait(10)
        worker.wait(10)  # the SIGTERM reached the worker group
        raise subprocess.CalledProcessError(worker.returncode, argv)

    def pi_solve(self, task, sandbox=None, *, tool_session=None, started=None, allow_empty_stop=False):
        pi_running.set()
        assert pi_stopped.wait(20), "Pi kept running after its episode ended"
        raise RuntimeError("Pi process was stopped")

    def stop_pi(pi):
        seen["stopped_pi"] = pi
        pi_stopped.set()

    from alphadiana.harness.pi.agent import PiAgent

    monkeypatch.setattr(adapter, "run_native", run_native)
    monkeypatch.setattr(PiAgent, "_solve", pi_solve)
    monkeypatch.setattr(robot_pi, "_stop_pi", stop_pi)
    # No rd-sim launchers exist here; skip the host-wide process scan.
    monkeypatch.setattr(adapter._Worker, "_launchers", lambda self: [])
    agent = robot_pi.ApolloRobotPiAgent()
    assert agent.terminates_on_signal is True
    agent.setup(_settings(tmp_path))
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as caught:
        agent.solve(_task(tmp_path))
    partial = caught.value.partial_response
    assert partial.metadata["robotics_outcome"] == "infra_invalid"
    assert partial.metadata["infra_reason"] == cause, repr(caught.value.__cause__)
    if cause == "runner_terminated":
        assert seen["begin_s"] < 1 and seen["pi_stopped_by_begin"]
        assert caught.value.error_type == "runtime_error"
    assert seen["worker"].poll() is not None  # SIGTERM ended the worker group
    assert seen["stopped_pi"] is not None  # and the running Pi was stopped
    report = json.loads((seen["served"] / served.DONE_FILE).read_text())
    assert report["termination_reason"] == "external_error"
    assert adapter.unscored_score(partial).score is None


@pytest.mark.parametrize("exhausted", [False, True])
def test_native_pi_stops_keep_the_verdict_and_committed_usage(
    tmp_path, harness, monkeypatch, exhausted
):
    from alphadiana.harness._native import invocation
    from alphadiana.harness.pi.agent import PiAgent

    monkeypatch.setattr(PiAgent, "_solve", harness.native_solve)
    usage = {"prompt_tokens": 48, "completion_tokens": 9}
    report = {
        "model_input": ["text", "image"],
        "retry_policy": {"maxRetries": 3, "baseDelayMs": 5000},
    }
    exhaustion = {
        "prompt_tokens": 131500,
        "context_window": 131072,
        "compaction": {
            "enabled": True,
            "reserve_tokens": 16384,
            "keep_recent_tokens": 20000,
        },
    }

    def bridge(request, *args):
        if exhausted:
            message = {
                "role": "assistant",
                "stopReason": "stop",
                "usage": {"input": 48, "output": 9},
                "content": [{"type": "text", "text": "committed turn"}],
            }
            Path(request["events_path"]).write_text(
                json.dumps({"type": "message_end", "message": message}) + "\n"
            )
            diagnostic = {
                "stage": "context_exhausted",
                "context_exhaustion": exhaustion,
                **report,
            }
            raise subprocess.CalledProcessError(
                1, ["pi"], stderr=json.dumps(diagnostic)
            )
        result = {
            "answer": "",
            "finish_reason": "stop",
            "token_usage": usage,
            "trajectory": [{"role": "assistant", "content": "committed turn"}],
            "response_json": report,
        }
        return subprocess.CompletedProcess(["pi"], 0, json.dumps(result), "")

    monkeypatch.setattr(invocation, "run_bridge", bridge)
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    response = agent.solve(_task(tmp_path))
    assert response.metadata["robotics_outcome"] == "valid"
    assert harness.report["termination_reason"] == "final"
    assert len(response.trajectory) == 1
    pi = response.metadata["pi"]
    assert pi["token_usage"] == harness.report["usage"] == usage
    assert pi["finish_reason"] == (
        "context_exhausted_after_compaction" if exhausted else "stop"
    )
    if exhausted:
        assert pi["context_exhaustion"] == exhaustion
    scored = adapter.ApolloRoboticsScorer().score(_task(tmp_path), response)
    assert scored.correct is False and scored.score == 0


def test_other_native_failures_stay_infrastructure(tmp_path, harness):
    from alphadiana.harness._native.invocation import NativeHarnessError

    failure = NativeHarnessError("Native harness failed during tokenize")
    failure.error_type = "native_harness_tokenize"
    harness.pi_failure = failure
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    with pytest.raises(adapter.ApolloRoboticsExecutionError, match="Pi failed") as caught:
        agent.solve(_task(tmp_path))
    assert caught.value.partial_response.metadata["infra_reason"] == "agent_failed"
    assert harness.report["termination_reason"] == "external_error"


def test_pi_without_the_retry_policy_is_never_scored(tmp_path, harness):
    # A stale Pi bridge ignores transient_retry and runs Pi's 2/4/8 s default.
    harness.bridge_retry = {"maxRetries": 3, "baseDelayMs": 2000}
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    with pytest.raises(
        adapter.ApolloRoboticsExecutionError, match="retry policy"
    ) as caught:
        agent.solve(_task(tmp_path))
    assert (
        caught.value.partial_response.metadata["infra_reason"] == "agent_retry_policy"
    )


def test_vllm_endpoint_follows_shared_setting_with_remaining_context(tmp_path, harness):
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path))
    response = agent.solve(_task(tmp_path))
    _, pi_config, _ = harness.pi_tasks[0]
    assert pi_config["context_window"] == 131072 and "max_tokens" not in pi_config
    assert pi_config["runtime_settings"] == {
        "context_window": 131072,
        "output_budget": "remaining_context",
        "sampling": {"temperature": 1, "top_p": 0.95, "seed": 0},
        "reasoning": "medium",
        "compaction": {
            "enabled": True,
            "reserve_tokens": 16384,
            "keep_recent_tokens": 20000,
        },
        "transient_retries": 3,
    }
    settings = response.metadata["general_baseline"]["model_settings"]
    assert settings["max_output_tokens"] == "remaining_context"
    assert settings["context_window"] == 131072 and settings["override"] is None


def test_api_endpoint_uses_the_provider_output_cap_and_supported_sampling(
    tmp_path, harness
):
    settings = {**_settings(tmp_path), "endpoint": "api"}
    with pytest.raises(ValueError, match="pi.max_tokens"):
        robot_pi.validate_robot_pi_config(settings)
    settings["pi"] = {**settings["pi"], "max_tokens": 32768}
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(settings)
    response = agent.solve(_task(tmp_path))
    _, pi_config, _ = harness.pi_tasks[0]
    assert "runtime_settings" not in pi_config
    assert pi_config["max_tokens"] == 32768 and pi_config["context_window"] == 131072
    assert pi_config["sampling_params"] == {"temperature": 1, "top_p": 0.95}
    recorded = response.metadata["general_baseline"]["model_settings"]
    assert recorded["max_output_tokens"] == 32768 and recorded["endpoint"] == "api"


def test_settings_that_differ_from_shared_setting_need_a_label(tmp_path):
    settings = _settings(tmp_path)
    settings["pi"] = {**settings["pi"], "reasoning": "high"}
    with pytest.raises(ValueError, match="differ from shared_setting"):
        robot_pi.validate_robot_pi_config(settings)
    settings["shared_setting_override"] = "high-effort ceiling"
    robot_pi.validate_robot_pi_config(settings)
    _, provenance = robot_pi.shared_pi_settings(settings)
    assert provenance["override"] == {
        "label": "high-effort ceiling",
        "settings": {"reasoning": "high"},
    }


def test_native_stderr_is_persisted_redacted_in_record_and_receipt(tmp_path, harness):
    failure = RuntimeError("Native harness failed during execution [PodmanError]")
    failure.native_stderr = "Error: model request failed with key sk-test-secret-value"
    failure.runtime_metadata = {
        "podman_create_argv": ["podman", "create", "--read-only"],
        "podman_network": "slirp4netns:allow_host_loopback=true",
    }
    harness.pi_failure = failure
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path, "pi-coding"))
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as caught:
        agent.solve(_task(tmp_path))
    assert "native stderr tail: Error: model request failed" in str(caught.value)
    assert "sk-test-secret-value" not in str(caught.value)
    pi = caught.value.partial_response.metadata["pi"]
    assert "model request failed" in pi["native_stderr"]
    assert "sk-test-secret-value" not in json.dumps(pi)
    assert pi["podman_create_argv"] == ["podman", "create", "--read-only"]


def test_a_stopped_pi_run_keeps_its_traced_trajectory_and_usage(tmp_path, harness):
    from alphadiana.harness.base import AgentResponse

    failure = RuntimeError("Native harness failed during container [PodmanError]")
    failure.partial_response = AgentResponse(
        answer=None,
        trajectory=[{"role": "assistant", "content": "moved"}],
        token_usage={"prompt_tokens": 40, "completion_tokens": 3},
        metadata={"trajectory_source": "pi_events_trace"},
    )
    failure.runtime_metadata = {"model_proxy": {"requests": 2, "rejected": 0}}
    harness.pi_failure = failure
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup(_settings(tmp_path, "pi-coding"))
    with pytest.raises(adapter.ApolloRoboticsExecutionError) as caught:
        agent.solve(_task(tmp_path))
    partial = caught.value.partial_response
    assert partial.trajectory == [{"role": "assistant", "content": "moved"}]
    assert partial.token_usage == {"prompt_tokens": 40, "completion_tokens": 3}
    pi = partial.metadata["pi"]
    assert pi["token_usage"] == {"prompt_tokens": 40, "completion_tokens": 3}
    assert pi["trajectory_source"] == "pi_events_trace"
    assert pi["model_proxy"] == {"requests": 2, "rejected": 0}


def test_dry_run_prints_the_served_pi_coding_podman_commands(tmp_path):
    import yaml

    settings = _settings(tmp_path, "pi-coding")
    experiment = tmp_path / "experiment.yaml"
    experiment.write_text(
        yaml.safe_dump(
            {
                "run_id": "dry",
                "agent": {
                    "name": "apollo_robot_pi",
                    "version": "v",
                    "config": settings,
                },
                "benchmark": {"name": "robodojo", "config": {}},
                "scorer": {"name": "apollo_robotics_episode"},
            }
        )
    )
    printed = robot_pi.podman_dry_run(str(experiment))
    create = printed["create"]
    assert create.startswith("podman create --name diana-pi-DRYRUN")
    for flag in (
        "--network none",
        "/diana-sockets:ro",
        "/diana-trace:rw",
        "--read-only",
        "--cap-drop=ALL",
        "--pull=never",
        "/opt/runtime/bin/python /opt/bridge.py",
    ):
        assert flag in create
    assert printed["api_base"] == "http://127.0.0.1:19400/v1"
    assert printed["mcp_endpoint"] == "/diana-sockets/tools.sock"
    assert "served_relay" in printed["mcp_relay"]


def test_a_pi_wrapper_outside_its_package_fails_at_setup(tmp_path):
    settings = _settings(tmp_path)
    wrapper = tmp_path / "pi-wrapper"
    wrapper.write_text(f"#!/bin/sh\necho {pinned_pi_version()}\n")
    wrapper.chmod(0o755)
    settings["pi"] = {**settings["pi"], "pi_bin": str(wrapper)}
    with pytest.raises(ValueError, match="not inside the pinned Pi package"):
        robot_pi.ApolloRobotPiAgent().setup(settings)


def test_pi_recipe_gate_uses_the_episode_model_label(tmp_path, harness, monkeypatch):
    import hashlib
    from alphadiana.harness.apollo.robotics import gate as robotics_gate

    settings = _settings(tmp_path)
    path = settings["config_paths"]["robodojo-task"]
    seen = {}

    def gate(config, *, recipe_env, **kwargs):
        seen.update(recipe_env)
        return {
            "recipes": {
                path: {
                    "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                    "composed_sha256": "frozen",
                    "runtimes": {"robot_agent": {"type": "external", "agent": "served"}},
                }
            }
        }

    monkeypatch.setattr(robotics_gate, "reportable_provenance", gate)
    agent = robot_pi.ApolloRobotPiAgent()
    agent.setup({**settings, "reportable": True})
    agent.solve(_task(tmp_path))
    label = "ALPHAAPOLLO_SERVED_MODEL_LABEL"
    assert (
        seen[label]
        == harness.workers[0]["env"][label]
        == "diana-pi:llm-tools:qwen3.8-27b-fp8"
    )
    assert harness.workers[0]["request"]["composed_sha256"] == "frozen"
