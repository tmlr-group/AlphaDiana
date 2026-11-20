"""Deployment must be admitted durably before its owned worker can act."""

import copy
import importlib
import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from alphacore.storage import LeaseBusyError

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.results.attempts import AttemptAuthority
from alphadiana.services.evaluation.job_manager import UncertainDeploymentError
from alphadiana.services.evaluation.models import (
    CreateJobRequest,
    DeployAndRunRequest,
    JobStatus,
)
from alphadiana.services.evaluation.service import DashboardService
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry


@pytest.fixture
def subject(monkeypatch):
    events = []
    # Load the built-in decorator before replacing its supported registry key.
    importlib.import_module("alphadiana.harness.openclaw.agent")

    class Data(Benchmark):
        def load_tasks(self, config):
            return [BenchmarkTask("one", "Return two", "2")]

    class Subject(Agent):
        def setup(self, config):
            events.append(("setup", dict(config)))

        def solve(self, task, sandbox=None):
            events.append(("solve", task.task_id))
            return AgentResponse(answer="2")

    monkeypatch.setitem(AgentRegistry._registry, "openclaw", Subject)
    monkeypatch.setitem(BenchmarkRegistry._registry, "deployment_fixture", Data)
    return events


def request(**options):
    return DeployAndRunRequest(
        run_id="run",
        benchmark_name="deployment_fixture",
        scorer_name="numeric",
        **options,
    )


def join(service, job_id):
    worker = service.job_manager._threads[job_id]
    worker.join(10)
    assert not worker.is_alive(), "owned worker did not finish"
    return service.job_manager.get_job(job_id)


def successful_deployment(service, observed):
    async def deploy(deploy_id, *args, **kwargs):
        rows = json.loads(Path(service.job_manager._jobs_file).read_text())
        observed.append((threading.current_thread(), rows))
        deployed = service.sandbox_manager.get_deploy_job(deploy_id)
        deployed.status = "completed"
        deployed.sandbox_id = "test-resource"
        deployed.api_base = "http://fixture.invalid/v1"

    return deploy


def test_deployment_persistence_failure_prevents_external_dispatch(
    tmp_path, monkeypatch
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    marker = tmp_path / "external-effect"
    started = []
    original_start = threading.Thread.start

    def track_start(thread):
        started.append(thread)
        original_start(thread)

    async def external_effect(*args, **kwargs):
        marker.write_text("external dispatch occurred")

    monkeypatch.setattr(threading.Thread, "start", track_start)
    monkeypatch.setattr(service.sandbox_manager, "_async_deploy", external_effect)
    obstacle = tmp_path / "results/.jobs.json.tmp"
    obstacle.mkdir()
    try:
        with pytest.raises(OSError):
            service.deploy_and_run(DeployAndRunRequest(run_id="admission"))
        for thread in started:
            thread.join(5)
            assert not thread.is_alive(), "the test-owned deployment did not finish"
        assert not marker.exists(), "deployment ran before required admission committed"
        assert started == []
        assert service.job_manager._jobs == {}
    finally:
        obstacle.rmdir()
        service.close(timeout=5)


def test_owned_deployment_observes_durable_admission_then_real_evaluation(
    tmp_path, monkeypatch, subject
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    observed = []
    monkeypatch.setattr(
        service.sandbox_manager,
        "_async_deploy",
        successful_deployment(service, observed),
    )
    monkeypatch.setattr(service.job_manager, "_probe_gateway", lambda url: True)
    try:
        result = service.deploy_and_run(request(model_api_key="private-model-secret"))
        job = join(service, result["job_id"])
        assert job.status == "completed", job.error
        assert job.worker_state == "drained"
        assert job.deployment_state == "finished"
        assert len(observed) == 1
        worker, rows = observed[0]
        assert worker is service.job_manager._threads[job.job_id]
        assert rows[0]["job_id"] == job.job_id
        assert rows[0]["status"] == "pending"
        assert rows[0]["deployment_state"] == "dispatching"
        assert rows[0]["deployment_id"] == result["deploy_id"]
        assert (
            rows[0]["original_request"]["metadata"]["deploy_id"] == result["deploy_id"]
        )
        persisted = json.loads(Path(service.job_manager._jobs_file).read_text())[0]
        assert persisted["deployment_result"]["sandbox_id"] == "test-resource"
        assert "private-model-secret" not in json.dumps(persisted)
        assert subject[0][1]["api_base"] == "http://fixture.invalid/v1"
        assert subject[1:] == [("solve", "one")]
        assert len((tmp_path / "results/run.jsonl").read_text().splitlines()) == 1
        # Tracked redo must refuse before a second deployment, not just before
        # a second subject invocation after new resources have been created.
        redo = service.deploy_and_run(request(redo_all=True))
        refused = join(service, redo["job_id"])
        assert refused.status == "failed" and "distinct" in refused.error
        assert refused.deployment_state == "not_started"
        assert len(observed) == 1
    finally:
        service.close(timeout=10)


@pytest.mark.parametrize("deployment_fails", [False, True])
def test_cancel_and_close_retain_ownership_until_deployment_drains(
    tmp_path, monkeypatch, subject, deployment_fails
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    entered, release = threading.Event(), threading.Event()

    async def deploy(deploy_id, *args, **kwargs):
        entered.set()
        assert release.wait(10), "test must release its owned deployment"
        if deployment_fails:
            raise OSError("external deployment may have partially acted")
        job = service.sandbox_manager.get_deploy_job(deploy_id)
        job.status, job.api_base = "completed", "http://fixture.invalid/v1"

    monkeypatch.setattr(service.sandbox_manager, "_async_deploy", deploy)
    try:
        result = service.deploy_and_run(request())
        assert entered.wait(5)
        owner = Runner(
            ExperimentConfig(
                run_id="run",
                output_dir=str(tmp_path / "results"),
                agent_name="openclaw",
                agent_version="",
                benchmark_name="deployment_fixture",
                scorer_name="numeric",
            )
        )
        try:
            with pytest.raises(LeaseBusyError):
                owner.acquire_run()
        finally:
            owner.teardown()
        service.cancel_job(result["job_id"])
        with pytest.raises(TimeoutError, match="not drained"):
            service.close(timeout=0)
        job = service.job_manager.get_job(result["job_id"])
        assert (job.status, job.worker_state, job.deployment_state) == (
            "cancelled",
            "draining",
            "dispatching",
        )
        assert not service.job_manager._directory_lease.closed
        release.set()
        job = join(service, job.job_id)
        assert (job.status, job.worker_state, job.deployment_state) == (
            "cancelled",
            "drained",
            "unknown" if deployment_fails else "finished",
        )
        if deployment_fails:
            with pytest.raises(UncertainDeploymentError):
                service.resume_job(job.job_id)
        assert subject == []
    finally:
        release.set()
        service.close(timeout=10)


@pytest.mark.parametrize("blocked_by", ["live_owner", "uncertain_attempt"])
def test_run_authority_refuses_before_external_deployment(
    tmp_path, monkeypatch, blocked_by
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    owner = Runner(
        ExperimentConfig(
            run_id="run",
            output_dir=str(tmp_path / "results"),
            agent_name="openclaw",
            agent_version="",
            benchmark_name="deployment_fixture",
            scorer_name="numeric",
        )
    )
    monkeypatch.setattr(
        service.sandbox_manager,
        "_async_deploy",
        lambda *a, **k: pytest.fail("unexpected dispatch"),
    )
    try:
        if blocked_by == "live_owner":
            owner.acquire_run()
        else:
            AttemptAuthority(tmp_path / "results", "run").admit("one", 0)
        result = service.deploy_and_run(request())
        job = join(service, result["job_id"])
        assert job.status == "failed" and job.error
        assert job.deployment_state == "not_started"
        assert service.sandbox_manager.list_deploy_jobs() == []
    finally:
        owner.teardown()
        service.close(timeout=10)


@pytest.mark.parametrize("phase", ["dispatching", "finished"])
def test_deployment_state_write_failure_never_proceeds_to_evaluation(
    tmp_path, monkeypatch, subject, phase
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    observed = []
    monkeypatch.setattr(
        service.sandbox_manager,
        "_async_deploy",
        successful_deployment(service, observed),
    )
    persist = service.job_manager._persist_jobs
    injected = []

    def fail_state():
        if not injected and any(
            j.deployment_state == phase for j in service.job_manager._jobs.values()
        ):
            injected.append(phase)
            raise OSError("required deployment acknowledgement write failed")
        persist()

    monkeypatch.setattr(service.job_manager, "_persist_jobs", fail_state)
    try:
        result = service.deploy_and_run(request())
        job = join(service, result["job_id"])
        assert injected == [phase]
        assert job.status == "failed" and "acknowledgement" in job.error
        assert subject == []
        assert len(observed) == (phase == "finished")
        assert job.deployment_state == (
            "unknown" if phase == "finished" else "not_started"
        )
        if phase == "finished":
            with pytest.raises(UncertainDeploymentError):
                service.resume_job(job.job_id)
            with pytest.raises(UncertainDeploymentError):
                service.deploy_and_run(request())
            assert len(observed) == 1
    finally:
        service.close(timeout=10)


def test_deploy_resume_admission_failure_retains_original_and_never_dispatches(
    tmp_path, monkeypatch
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    old = JobStatus(
        job_id="old",
        run_id="run",
        status="failed",
        worker_state="drained",
        deployment_state="finished",
        deployment_id="old-deploy",
        original_request={
            "run_id": "run",
            "agent_name": "openclaw",
            "benchmark_name": "deployment_fixture",
            "metadata": {
                "deploy_and_run": True,
                "model_api_base": "http://fixture.invalid",
                "base_model": "fixture",
            },
        },
    )
    manager = service.job_manager
    manager._jobs[old.job_id] = old
    manager._job_logs[old.job_id] = io.StringIO("prior evidence")
    with manager._lock:
        manager._persist_jobs()
    before = Path(manager._jobs_file).read_bytes()
    request_before = copy.deepcopy(old.original_request)
    monkeypatch.setattr(
        service, "_resolve_key_from_api_base", lambda url: "fixture-private-key"
    )
    monkeypatch.setattr(
        threading.Thread, "start", lambda thread: pytest.fail("unexpected worker")
    )
    obstacle = tmp_path / "results/.jobs.json.tmp"
    obstacle.mkdir()
    try:
        with pytest.raises(OSError):
            service.resume_job(old.job_id)
        assert Path(manager._jobs_file).read_bytes() == before
        assert manager.get_job(old.job_id) is old
        assert old.original_request == request_before
        assert service.sandbox_manager.list_deploy_jobs() == []
    finally:
        obstacle.rmdir()
        service.close(timeout=10)


CRASHING_DEPLOYMENT = r"""
import os,sys,threading
from pathlib import Path
import alphadiana
from alphadiana.services.evaluation.service import DashboardService
from alphadiana.services.evaluation.models import DeployAndRunRequest
assert Path(alphadiana.__file__).resolve()==Path(sys.argv[2]).resolve()
service=DashboardService(Path(sys.argv[1])/'results',Path(sys.argv[1])/'configs')
async def deploy(*args,**kwargs):
    with (Path(sys.argv[1])/'external-effect').open('w') as f:
        f.write('dispatched');f.flush();os.fsync(f.fileno())
    os._exit(23)
service.sandbox_manager._async_deploy=deploy
service.deploy_and_run(DeployAndRunRequest(run_id='run'))
threading.Event().wait(10)
raise RuntimeError('deployment did not run')
"""


def test_crashed_deployment_refuses_replay_and_preserves_uncertain_history(tmp_path):
    import alphadiana

    child = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            CRASHING_DEPLOYMENT,
            str(tmp_path),
            alphadiana.__file__,
        ],
        capture_output=True,
        text=True,
        timeout=15,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    assert child.returncode == 23, child.stdout + child.stderr
    history = tmp_path / "results/.jobs.json"
    before = history.read_bytes()
    rows = json.loads(before)
    assert len(rows) == 1 and rows[0]["deployment_state"] == "dispatching"
    # An older completed same-run entry must not hide the uncertain record.
    rows.append(
        dict(
            rows[0],
            job_id="older",
            status="completed",
            worker_state="drained",
            deployment_state="finished",
        )
    )
    history.write_text(json.dumps(rows))
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    job_id = rows[0]["job_id"]
    try:
        job = service.job_manager.get_job(job_id)
        assert job is not None and job.deployment_state == "unknown"
        for action in [
            lambda: service.resume_job(job_id),
            lambda: service.deploy_and_run(request()),
            lambda: service.create_job(
                CreateJobRequest(
                    run_id="run", agent_name="direct_llm", benchmark_name="aime"
                )
            ),
            lambda: service.job_manager.remove_job(job_id),
            lambda: service.job_manager.delete_run_data("run"),
        ]:
            with pytest.raises(UncertainDeploymentError) as caught:
                action()
            assert caught.value.job_id == job_id
        assert (tmp_path / "external-effect").read_text() == "dispatched"
        assert service.job_manager._threads == {}
        assert service.sandbox_manager.list_deploy_jobs() == []
    finally:
        service.close(timeout=5)
