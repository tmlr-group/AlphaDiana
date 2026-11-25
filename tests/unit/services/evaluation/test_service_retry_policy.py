"""Explicit no-retry service jobs preserve their policy across execution/resume."""

import hashlib
import json
import time

import pytest
from pydantic import ValidationError

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.services.evaluation.job_manager import JobManager
from alphadiana.services.evaluation.models import CreateJobRequest
from alphadiana.services.evaluation.service import DashboardService
from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry


def request(**kwargs):
    return CreateJobRequest(
        agent_name="service_retry_fixture",
        benchmark_name="service_retry_fixture",
        **kwargs,
    )


@pytest.mark.parametrize("value", [-1, True, 1.5, "0"])
def test_invalid_retry_counts_are_rejected(value):
    with pytest.raises(ValidationError):
        request(task_retries=value)


def test_existing_default_identity_is_unchanged_and_zero_is_distinct():
    default = request()
    assert default.task_retries == 1
    parts = JobManager._run_identity_parts(default)
    assert "task_retries" not in parts
    digest = hashlib.sha256(
        json.dumps(
            parts, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()[:12]
    assert JobManager._deterministic_run_id(default).endswith(digest)
    assert JobManager._deterministic_run_id(request(task_retries=1)) == (
        JobManager._deterministic_run_id(default)
    )
    assert JobManager._deterministic_run_id(request(task_retries=0)) != (
        JobManager._deterministic_run_id(default)
    )


def wait(service, job):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = service.get_job(job.job_id)
        if current.worker_state == "drained":
            return current
        time.sleep(0.01)
    raise AssertionError("Owned service worker did not drain")


@pytest.mark.parametrize("retries", [0, 1, 2])
def test_execution_saved_config_and_resume_keep_requested_policy(
    tmp_path, monkeypatch, retries
):
    admitted = []
    calls = []

    class Data(Benchmark):
        def load_tasks(self, config):
            return [BenchmarkTask("one", "Return two", "2")]

    class Subject(Agent):
        def setup(self, config):
            pass

        def solve(self, task, sandbox=None):
            calls.append(task.task_id)
            return AgentResponse(answer="2")

    monkeypatch.setitem(AgentRegistry._registry, "service_retry_fixture", Subject)
    monkeypatch.setitem(BenchmarkRegistry._registry, "service_retry_fixture", Data)
    from alphadiana.workflows import runner

    class ObservedRunner(runner.Runner):
        def __init__(self, config, *args, **kwargs):
            admitted.append(config.task_retries)
            super().__init__(config, *args, **kwargs)

    monkeypatch.setattr(runner, "Runner", ObservedRunner)
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    try:
        job = service.create_job(request(task_retries=retries, scorer_name="numeric"))
        assert wait(service, job).status == "completed"
        assert admitted and all(value == retries for value in admitted)
        assert calls == ["one"]
        restored = service._reconstruct_request_from_yaml(service.loader, job.run_id)
        assert restored["task_retries"] == retries
        assert service.get_job(job.job_id).original_request["task_retries"] == retries
        resumed = service.resume_job(job.job_id)
        assert wait(service, resumed).status == "completed"
        assert calls == ["one"], "Completed resume dispatched the subject again"
        assert all(value == retries for value in admitted)
    finally:
        service.close(timeout=10)


def test_legacy_saved_config_retains_historical_default():
    class LegacyLoader:
        def load_config(self, run_id):
            return {"agent": {"name": "direct_llm"}, "benchmark": {"name": "custom"}}

    restored = DashboardService._reconstruct_request_from_yaml(
        None, LegacyLoader(), "old"
    )
    assert restored["task_retries"] == 1
