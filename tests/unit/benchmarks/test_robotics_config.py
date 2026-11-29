"""Robotics datasets require native execution and scoring at both entry points."""

import sys

import pytest
import yaml
from click.testing import CliRunner

import alphadiana as ad
from alphacore_cli.evaluation.commands import main
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator
from alphadiana.harness.direct_llm.agent import DirectLLMAgent
from alphadiana.harness.direct_vla.agent import DirectVLAAgent


def configuration(benchmark, agent_name, scorer_name, output_dir):
    agent_config = (
        {
            "python_executable": sys.executable,
            "policy": {
                "host": "127.0.0.1",
                "port": 8000,
                "checkpoint": "constructed-fixture",
                "runtime_version": "fixture-1",
            },
        }
        if agent_name == "direct_vla"
        else {"model": "constructed-fixture", "api_base": "http://127.0.0.1:9/v1"}
    )
    selection = (
        {"suites": ["libero_10_task"], "task_indices": [0]}
        if benchmark == "liberopro"
        else {"task_names": ["CloseFridge"]}
    )
    return ExperimentConfig(
        agent_name=agent_name,
        agent_version="0.1",
        agent_config=agent_config,
        benchmark_name=benchmark,
        benchmark_config=selection,
        scorer_name=scorer_name,
        task_retries=0,
        redo_all=True,
        output_dir=str(output_dir),
        run_id="robotics-config-fixture",
    )


@pytest.mark.parametrize("benchmark", ["liberopro", "robocasa"])
@pytest.mark.parametrize(
    "agent_name,scorer_name,expected",
    [
        ("direct_vla", "native_episode", []),
        ("direct_llm", "native_episode", ["agent 'direct_vla'"]),
        ("direct_vla", "exact_match", ["scorer 'native_episode'"]),
        (
            "direct_llm",
            "exact_match",
            ["agent 'direct_vla'", "scorer 'native_episode'"],
        ),
    ],
)
def test_robotics_pairing_is_owned_by_benchmark(
    tmp_path, benchmark, agent_name, scorer_name, expected
):
    config = configuration(benchmark, agent_name, scorer_name, tmp_path / "results")
    errors = ConfigValidator().validate(config)
    if not expected:
        assert errors == []
    for message in expected:
        assert any(
            f"benchmark '{benchmark}'" in error and message in error for error in errors
        )


@pytest.fixture
def forbid_runtime_start(monkeypatch):
    def forbidden_setup(*args, **kwargs):
        pytest.fail("Invalid robotics pairing initialized a model or simulator runtime")

    monkeypatch.setattr(DirectLLMAgent, "setup", forbidden_setup)
    monkeypatch.setattr(DirectVLAAgent, "setup", forbidden_setup)


_INVALID_PAIRS = [
    ("direct_llm", "exact_match"),
    ("direct_llm", "native_episode"),
    ("direct_vla", "exact_match"),
]


@pytest.mark.parametrize("benchmark", ["liberopro", "robocasa"])
@pytest.mark.parametrize("agent_name,scorer_name", _INVALID_PAIRS)
def test_public_api_refuses_pairing_before_runtime_or_output(
    tmp_path, forbid_runtime_start, benchmark, agent_name, scorer_name
):
    output = tmp_path / "results"
    config = configuration(benchmark, agent_name, scorer_name, output)
    with pytest.raises(ValueError, match=f"benchmark '{benchmark}' must use"):
        ad.runner(
            output_dir=str(output), run_id=config.run_id, task_retries=0, redo_all=True
        ).compute(
            agent=ad.agent(agent_name, version="0.1", **config.agent_config),
            data=ad.dataset(benchmark, **config.benchmark_config),
            scorer=ad.scorer.create(scorer_name),
        )
    assert not output.exists()


@pytest.mark.parametrize("benchmark", ["liberopro", "robocasa"])
@pytest.mark.parametrize("agent_name,scorer_name", _INVALID_PAIRS)
@pytest.mark.parametrize("command", ["validate", "run"])
def test_cli_refuses_pairing_before_runtime_or_output(
    tmp_path, forbid_runtime_start, benchmark, agent_name, scorer_name, command
):
    output = tmp_path / "results"
    config = configuration(benchmark, agent_name, scorer_name, output)
    config_path = tmp_path / "experiment.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "run_id": config.run_id,
                "agent": {
                    "name": agent_name,
                    "version": "0.1",
                    "config": config.agent_config,
                },
                "benchmark": {"name": benchmark, "config": config.benchmark_config},
                "scorer": {"name": scorer_name},
                "task_retries": 0,
                "redo_all": True,
                "output_dir": str(output),
            }
        ),
        encoding="utf-8",
    )
    result = CliRunner().invoke(main, [command, str(config_path)])
    assert result.exit_code == 1, result.output
    assert f"benchmark '{benchmark}' must use" in result.output
    assert not output.exists()
