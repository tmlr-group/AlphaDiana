"""Native mini-SWE-agent v2 adapter."""

import json
from pathlib import Path

import yaml
import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.mini_swe_agent import agent as module


def _config(tmp_path, **overrides):
    return {
        "executable": "/opt/mini-extra",
        "output_dir": str(tmp_path / "output"),
        "model": "qwen3.8-27b-fp8",
        "api_base": "http://127.0.0.1:19400/v1",
        "api_key": "fixture",
        "container_engine": "podman",
        "max_turns": 40,
        "timeout_sec": 1800,
        "command_timeout": 120,
        **overrides,
    }


def _task():
    return BenchmarkTask(
        "swe_fixture__issue-1",
        "Fix the fixture issue",
        "gold patch",
        metadata={"instance_id": "fixture__issue-1"},
    )


def test_runs_single_swebench_instance_and_extracts_submission(tmp_path, monkeypatch):
    captured = {}

    def run_native(argv, *, cwd, env, log, timeout):
        del log, timeout
        captured.update(argv=argv, cwd=cwd, env=env)
        output = Path(argv[argv.index("--output") + 1])
        first_config = argv.index("--config")
        runtime_config = Path(argv[argv.index("--config", first_config + 1) + 1])
        captured["runtime_config"] = yaml.safe_load(runtime_config.read_text())
        output.write_text(
            json.dumps(
                {
                    "info": {
                        "exit_status": "Submitted",
                        "submission": "diff --git a/x b/x\n",
                    },
                    "messages": [
                        {"role": "system", "content": "system"},
                        {"role": "user", "content": "task"},
                        {
                            "role": "assistant",
                            "content": "done",
                            "extra": {
                                "response": {
                                    "usage": {
                                        "prompt_tokens": 11,
                                        "completion_tokens": 7,
                                    }
                                }
                            },
                        },
                    ],
                }
            )
        )

    monkeypatch.setattr(module, "run_native", run_native)
    agent = module.MiniSWEAgent()
    agent.setup(
        _config(
            tmp_path,
            temperature=1.0,
            top_p=0.95,
            top_k=20,
            enable_thinking=True,
        )
    )
    response = agent.solve(_task())

    assert response.answer == "diff --git a/x b/x\n"
    assert response.finish_reason == "stop"
    assert response.token_usage == {
        "prompt_tokens": 11,
        "completion_tokens": 7,
        "total_tokens": 18,
    }
    assert "swebench-single" in captured["argv"]
    assert "fixture__issue-1" in captured["argv"]
    assert "--exit-immediately" in captured["argv"]
    assert captured["env"]["DOCKER_HOST"].startswith("unix://")
    runtime = captured["runtime_config"]
    assert runtime["model"]["model_name"] == "openai/qwen3.8-27b-fp8"
    assert runtime["model"]["model_kwargs"]["extra_body"]["top_k"] == 20
    assert runtime["environment"]["executable"] == "podman"
    assert runtime["environment"]["run_args"] == ["--rm", "--user", "0:0"]


def test_luna_does_not_inherit_qwen_sampling(tmp_path, monkeypatch):
    captured = {}

    def run_native(argv, *, cwd, env, log, timeout):
        del cwd, env, log, timeout
        first_config = argv.index("--config")
        runtime_config = Path(argv[argv.index("--config", first_config + 1) + 1])
        captured.update(yaml.safe_load(runtime_config.read_text()))
        Path(argv[argv.index("--output") + 1]).write_text(
            json.dumps({"info": {}, "messages": []})
        )

    monkeypatch.setattr(module, "run_native", run_native)
    agent = module.MiniSWEAgent()
    agent.setup(
        _config(tmp_path, model="gpt-6-luna", api_base="https://luna.example/v1")
    )
    response = agent.solve(_task())

    assert response.answer == ""
    assert response.finish_reason == "length"
    assert "top_k" not in captured["model"]["model_kwargs"]
    assert "temperature" not in captured["model"]["model_kwargs"]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_seed_reaches_native_model_configuration(tmp_path, seed):
    agent = module.MiniSWEAgent()
    agent.setup(_config(tmp_path, seed=seed))
    path = tmp_path / "config.yaml"
    agent._runtime_config(path)
    assert yaml.safe_load(path.read_text())["model"]["model_kwargs"]["seed"] == seed
