"""Podman transport contracts; the pinned evaluator still owns score parsing."""

import importlib
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def evaluator(monkeypatch):
    module_name = "alphadiana.benchmarks.skydiscover._problems.podman"
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    monkeypatch.setitem(
        sys.modules,
        "skydiscover.evaluation.container_evaluator",
        SimpleNamespace(ContainerizedEvaluator=object),
    )
    monkeypatch.setitem(
        sys.modules,
        "skydiscover.evaluation.evaluation_result",
        SimpleNamespace(EvaluationResult=SimpleNamespace),
    )
    module = importlib.import_module(module_name)
    instance = module.PodmanEvaluator()
    instance.benchmark_dir = "/protected/benchmark/evaluator"
    instance.program_suffix = ".py"
    instance.env_vars = {"MODE": "fixture"}
    instance.config = SimpleNamespace(timeout=12)
    instance._parse_output = lambda text: SimpleNamespace(metrics=json.loads(text), artifacts={})
    yield instance
    sys.modules.pop(module_name, None)


def test_podman_keeps_candidate_off_host_and_cleans_container(monkeypatch, evaluator):
    calls = []

    def run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        command = arguments[1]
        output = {"build": "sha256:fixture\n", "run": "container-fixture\n"}.get(command, "")
        if "/benchmark/evaluate.sh" in arguments:
            output = '{"combined_score": 2.4}'
        return SimpleNamespace(stdout=output, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    evaluator.image_tag = evaluator._build_image()
    evaluator.container_id = evaluator._start_container()
    result = evaluator._run_container("print('candidate')", "train")
    evaluator.close()
    evaluator.close()

    assert result.metrics == {"combined_score": 2.4}
    assert all(arguments[0] == "podman" for arguments, _ in calls)
    assert all(kwargs["check"] for _, kwargs in calls)
    assert calls[0][0][-1] == "/protected/benchmark/evaluator"
    assert ["--network", "none"] == calls[1][0][4:6]
    injection, options = calls[2]
    candidate = injection[-1]
    assert candidate.startswith("/tmp/") and candidate.endswith(".py")
    assert options["input"] == "print('candidate')"
    assert calls[3][0][-3:] == ["/benchmark/evaluate.sh", candidate, "train"]
    assert calls[3][1]["timeout"] == 12
    assert calls[4][0] == ["podman", "exec", "container-fixture", "rm", "-f", candidate]
    assert calls[5][0] == ["podman", "rm", "--force", "container-fixture"]
    assert len(calls) == 6


def test_podman_timeout_still_removes_candidate(monkeypatch, evaluator):
    evaluator.container_id = "container-fixture"
    calls = []

    def run(arguments, **kwargs):
        calls.append(arguments)
        if "/benchmark/evaluate.sh" in arguments:
            raise subprocess.TimeoutExpired(arguments, kwargs["timeout"])
        return SimpleNamespace(stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    result = evaluator._run_container("print('candidate')", "test")
    assert result.metrics == {"error": 0.0, "timeout": True}
    assert calls[-1][-3:-1] == ["rm", "-f"]
    evaluator.close()


def test_podman_build_failure_is_not_a_score(monkeypatch, evaluator):
    def run(arguments, **_kwargs):
        raise subprocess.CalledProcessError(125, arguments, stderr="runtime unavailable")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError, match="125"):
        evaluator._build_image()


def test_cleanup_failure_does_not_replace_timeout(monkeypatch, evaluator):
    evaluator.container_id = "container-fixture"
    warning = Mock()
    monkeypatch.setattr(f"{type(evaluator).__module__}.logger.warning", warning)

    def run(arguments, **kwargs):
        if "/benchmark/evaluate.sh" in arguments:
            raise subprocess.TimeoutExpired(arguments, kwargs["timeout"])
        if "rm" in arguments:
            raise subprocess.CalledProcessError(125, arguments, stderr="cleanup unavailable")
        return SimpleNamespace(stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    result = evaluator._run_container("candidate", "test")
    evaluator.close()
    assert result.metrics == {"error": 0.0, "timeout": True}
    assert warning.call_count == 2


def test_evaluator_exit_retains_stderr_instead_of_raising_for_retry(monkeypatch, evaluator):
    evaluator.container_id = "container-fixture"

    def run(arguments, **kwargs):
        if "/benchmark/evaluate.sh" in arguments:
            raise subprocess.CalledProcessError(1, arguments, stderr="candidate crashed")
        return SimpleNamespace(stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    result = evaluator._run_container("candidate", "train")
    assert result.metrics == {"error": 0.0}
    assert result.artifacts == {"stderr": "candidate crashed", "exit_code": "1"}


def test_close_failure_does_not_escape_scorer_finally(monkeypatch, evaluator):
    evaluator.container_id = "container-fixture"
    warning = Mock()
    monkeypatch.setattr(f"{type(evaluator).__module__}.logger.warning", warning)

    def run(arguments, **kwargs):
        raise subprocess.TimeoutExpired(arguments, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", run)
    evaluator.close()
    warning.assert_called_once()
