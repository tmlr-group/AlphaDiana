"""Direct VLA configuration rejects unsupported execution before a child starts."""

import sys
from copy import deepcopy

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.engine.config.experiment_config import ExperimentConfig
from alphadiana.engine.config.validator import ConfigValidator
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
            "executable file",
        ),
        ({"episode_timeout_sec": 0}, "positive and finite"),
        ({"episode_timeout_sec": True}, "positive and finite"),
        ({"episode_timeout_sec": float("nan")}, "positive and finite"),
        ({"episode_timeout_sec": float("inf")}, "positive and finite"),
        ({"environment": {"INVALID=NAME": "value"}}, "string assignments"),
        ({"environment": {"VAR": 1}}, "string assignments"),
        ({"environment": {"VAR": "nul\0value"}}, "string assignments"),
        ({"policy": None}, "policy must be a mapping"),
        ({"unexpected": "value"}, "Unknown direct_vla options"),
    ],
)
def test_invalid_runtime_config_does_not_start_worker(
    runtime_config, monkeypatch, change, match
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("Configuration validation started a child process")

    monkeypatch.setattr(agent_module.subprocess, "Popen", forbidden_launch)
    with pytest.raises(ValueError, match=match):
        DirectVLAAgent().setup({**runtime_config, **change})


@pytest.mark.parametrize(
    "change,match",
    [
        ({"host": ""}, "host"),
        ({"checkpoint": " "}, "checkpoint"),
        ({"runtime_version": ""}, "runtime_version"),
        ({"port": True}, "port"),
        ({"port": 0}, "port"),
        ({"port": 65536}, "port"),
        ({"replan_steps": 10}, "replan_steps=5"),
        ({"replan_steps": True}, "replan_steps=5"),
        ({"expected_server_metadata": []}, "expected_server_metadata"),
        ({"unknown": "value"}, "policy requires"),
    ],
)
def test_policy_contract_is_explicit(runtime_config, change, match):
    runtime_config["policy"].update(change)
    with pytest.raises(ValueError, match=match):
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
        ({}, "robotics task"),
        ({"robotics": {"episode_index": 1}}, "robotics task"),
        ({"robotics": {"episode_index": 0}, "sample_index": 1}, "sample indexes"),
        ({"robotics": {"episode_index": 0}}, "Diana Runner"),
        (
            {
                "robotics": {"episode_index": 0},
                "_lifecycle_path": "/tmp/lifecycle",
                "execution_id": "../escape",
            },
            "Diana Runner",
        ),
    ],
)
def test_solve_requires_runner_bound_first_episode(
    runtime_config, monkeypatch, metadata, match
):
    def forbidden_launch(*args, **kwargs):
        pytest.fail("Invalid task started a child process")

    monkeypatch.setattr(agent_module.subprocess, "Popen", forbidden_launch)
    agent = DirectVLAAgent()
    agent.setup(runtime_config)
    task = BenchmarkTask(
        "synthetic-task", "Synthetic fixture", True, deepcopy(metadata)
    )
    with pytest.raises(ValueError, match=match):
        agent.solve(task)
