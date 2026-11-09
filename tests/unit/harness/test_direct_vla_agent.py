"""Direct VLA configuration rejects unsupported execution before a child starts."""

import sys
import json
from copy import deepcopy

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator
from alphadiana.harness.direct_vla import agent as agent_module
from alphadiana.harness.direct_vla.agent import DirectVLAAgent


@pytest.fixture
def runtime_config():
    return {
        "python_executable": sys.executable,
        "policy": {
            "host": "127.0.0.1",
            "port": 8000,
            "checkpoint": "synthetic-fixture",
            "runtime_version": "fixture-1",
        },
    }


@pytest.mark.parametrize(
    "change,match",
    [
        ({"python_executable": "python"}, "absolute path"),
        (
            {"python_executable": "/nonexistent/direct-vla-fixture-python"},
            "absolute path",
        ),
        ({"timeout": 0}, "positive, finite"),
        ({"timeout": True}, "positive, finite"),
        ({"timeout": float("nan")}, "positive, finite"),
        ({"timeout": float("inf")}, "positive, finite"),
        ({"episode_timeout_sec": 60}, "Unknown direct_vla options"),
        ({"environment": {"VAR": 1}}, "map variable names to strings"),
        ({"policy": None}, "policy must be a mapping"),
        ({"unexpected": "value"}, "Unknown direct_vla options"),
    ],
)
def test_invalid_runtime_config_does_not_start_worker(
    runtime_config, monkeypatch, change, match
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("Configuration validation started a child process")

    monkeypatch.setattr(agent_module, "run_native", forbidden_launch)
    with pytest.raises(ValueError, match=match):
        DirectVLAAgent().setup({**runtime_config, **change})


@pytest.mark.parametrize("timeout,expected", [(None, None), (10, 30)])
def test_explicit_unbounded_or_finite_stream_deadline(
    runtime_config, monkeypatch, tmp_path, timeout, expected
):
    agent = DirectVLAAgent()
    agent.setup({**runtime_config, "timeout": timeout})
    monkeypatch.setattr(agent, "_record_dir", lambda task: (tmp_path, tmp_path))
    observed = []

    def run(*args, **kwargs):
        observed.append(kwargs["timeout"])
        (tmp_path / "stream.json").write_text(json.dumps({"completed": True}))

    monkeypatch.setattr(agent_module, "run_native", run)
    result = agent._run_stream(
        BenchmarkTask("fixture", "public task", None), {"episode_count": 3}
    )
    assert observed == [expected] and not result.failure


@pytest.mark.parametrize(
    "change,match",
    [
        ({"host": ""}, "host"),
        ({"checkpoint": " "}, "checkpoint"),
        ({"runtime_version": ""}, "runtime_version"),
        ({"port": True}, "port"),
        ({"port": 0}, "port"),
        ({"port": 65536}, "port"),
        ({"expected_server_metadata": []}, "expected_server_metadata"),
        ({"replan_steps": 5}, "has unknown"),
        ({"unknown": "value"}, "has unknown"),
    ],
)
def test_policy_contract_is_explicit(runtime_config, change, match):
    runtime_config["policy"].update(change)
    with pytest.raises(ValueError, match=match):
        DirectVLAAgent().setup(runtime_config)


def test_explicit_policy_deadline_is_retained_for_the_worker(
    runtime_config, monkeypatch, tmp_path
):
    runtime_config["policy"]["infer_timeout_s"] = 300
    agent = DirectVLAAgent()
    agent.setup(runtime_config)
    monkeypatch.setattr(agent, "_record_dir", lambda task: (tmp_path, tmp_path))
    observed = []

    def run(*args, **kwargs):
        observed.append(json.loads((tmp_path / "request.json").read_text())["policy"])
        (tmp_path / "stream.json").write_text(json.dumps({"completed": True}))

    monkeypatch.setattr(agent_module, "run_native", run)
    agent._run_stream(
        BenchmarkTask("fixture", "public task", None), {"episode_count": 1}
    )
    assert observed[0]["infer_timeout_s"] == 300


@pytest.mark.parametrize(
    "timeout", [None, 0, -1, True, "300", float("inf"), float("nan")]
)
def test_bad_policy_deadline_fails_before_execution(runtime_config, timeout):
    runtime_config["policy"]["infer_timeout_s"] = timeout
    with pytest.raises(ValueError, match="infer_timeout_s"):
        DirectVLAAgent().setup(runtime_config)


@pytest.mark.parametrize(
    "field,value,match",
    [
        ("num_samples", 2, "num_samples=1"),
        ("max_concurrent", 2, "max_concurrent=1"),
        ("task_retries", 1, "task_retries=0"),
        ("redo_all", False, "redo_all=True"),
        ("benchmark_name", "aime", "benchmark liberopro or robocasa"),
        ("scorer_name", "exact_match", "scorer 'native_episode'"),
        ("sandbox_name", "local", "owns"),
    ],
)
def test_validator_refuses_incompatible_runner_options(
    runtime_config, field, value, match
):
    config = ExperimentConfig(
        agent_name="direct_vla",
        agent_version="0.1",
        agent_config=runtime_config,
        benchmark_name="liberopro",
        scorer_name="native_episode",
        task_retries=0,
        redo_all=True,
    )
    assert ConfigValidator().validate(config) == []
    setattr(config, field, value)
    assert any(match in error for error in ConfigValidator().validate(config))


@pytest.mark.parametrize(
    "metadata,match",
    [
        ({}, "liberopro or robocasa task"),
        (
            {"robotics": {"episode_index": 1, "episode_count": 2}},
            "in order from episode 0",
        ),
        ({"robotics": {"episode_index": 0, "episode_count": 1}}, "Diana Runner"),
        (
            {
                "robotics": {"episode_index": 0, "episode_count": 1},
                "_lifecycle_path": "/tmp/lifecycle",
                "execution_id": "../escape",
            },
            "Diana Runner",
        ),
    ],
)
def test_solve_requires_runner_bound_ordered_stream(
    runtime_config, monkeypatch, metadata, match
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("Invalid task started a child process")

    monkeypatch.setattr(agent_module, "run_native", forbidden_launch)
    agent = DirectVLAAgent()
    agent.setup(runtime_config)
    task = BenchmarkTask(
        "synthetic-task", "Synthetic fixture", True, deepcopy(metadata)
    )
    with pytest.raises(ValueError, match=match):
        agent.solve(task)


@pytest.mark.parametrize(
    "change,extra,match",
    [
        ({}, {"sample_index": 1}, "one sample"),
        ({"episode_index": 2}, {}, "in order"),  # Skips episode 1.
        ({"task_name": "other"}, {}, "in order"),  # Another stream's episode 1.
    ],
)
def test_solve_accepts_only_the_next_episode_of_the_open_stream(
    runtime_config, monkeypatch, tmp_path, change, extra, match
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("A later episode started a child process")

    monkeypatch.setattr(agent_module, "run_native", forbidden_launch)
    agent = DirectVLAAgent()
    agent.setup(runtime_config)
    identity = {"benchmark": "liberopro", "task_name": "fixture", "episode_count": 3}
    agent._stream = agent_module._StreamRun(
        identity, tmp_path, tmp_path, {}, "", next_index=1
    )
    episode = {**identity, "episode_index": 1, **change}
    task = BenchmarkTask(
        "synthetic-task", "Synthetic fixture", True, {"robotics": episode, **extra}
    )
    with pytest.raises(ValueError, match=match):
        agent.solve(task)
