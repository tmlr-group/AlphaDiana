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
        deployed._gateway_token = "fixture-resolved-gateway-credential"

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
    probes = []

    def probe(url, *, gateway_token):
        probes.append((url, gateway_token))
        return gateway_token == "fixture-resolved-gateway-credential"

    monkeypatch.setattr(service.job_manager, "_probe_gateway", probe)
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
        assert probes == [("http://fixture.invalid/v1", "fixture-resolved-gateway-credential")]
        assert subject[0][1]["gateway_token"] == "fixture-resolved-gateway-credential"
        for public in (
            service.sandbox_manager.list_deploy_jobs(),
            job.model_dump(),
            persisted,
            (tmp_path / "configs/run.yaml").read_text(),
            service.job_manager.get_job_logs(job.job_id),
        ):
            assert "fixture-resolved-gateway-credential" not in str(public)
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


@pytest.mark.parametrize("num_sandboxes", [1, 3])
@pytest.mark.parametrize("configured_token", [None, "OPENCLAW", "fixture-explicit-gateway-credential"])
def test_real_deploy_uses_one_private_resolved_token(
    tmp_path, monkeypatch, num_sandboxes, configured_token,
):
    import asyncio
    import socket
    import tempfile
    import types
    from contextlib import nullcontext
    from types import SimpleNamespace

    import httpx
    import yaml

    from alphadiana.harness.openclaw.security import is_weak_openclaw_gateway_token
    from alphadiana.services.evaluation import sandbox_manager as deployment

    if configured_token is None:
        monkeypatch.delenv("OPENCLAW_GATEWAY_TOKEN", raising=False)
    else:
        monkeypatch.setenv("OPENCLAW_GATEWAY_TOKEN", configured_token)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(deployment, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(deployment, "_get_rock_urls", lambda: ("http://fixture/admin", "http://fixture/proxy"))
    monkeypatch.setattr(deployment, "configure_rock_runtime_for_image", lambda image: None)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=1))
    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: nullcontext())

    async def no_sleep(seconds):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    installed = {}
    manager = deployment.SandboxManager()
    job = deployment.DeployJob("fixture-deploy")
    manager._deploy_jobs[job.deploy_id] = job

    class Sandbox:
        def __init__(self, config):
            self.sandbox_id = f"fixture-{len(installed)}"
            # Allocate an ID before the first asynchronous operation.
            installed[self.sandbox_id] = None
            self.agent = self

        async def start(self):
            pass

        async def get_status(self):
            return SimpleNamespace(is_alive=True, status="running")

        async def install(self, *, config):
            installed[self.sandbox_id] = yaml.safe_load(Path(config).read_text())["env"]["OPENCLAW_GATEWAY_TOKEN"]

        async def run(self, prompt):
            pass

    monkeypatch.setitem(sys.modules, "rock.sdk.sandbox.client", types.SimpleNamespace(Sandbox=Sandbox))
    monkeypatch.setitem(sys.modules, "rock.sdk.sandbox.config", types.SimpleNamespace(SandboxConfig=lambda **options: options))
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/models"):
            sid = request.url.path.split("/sandboxes/")[1].split("/")[0]
            assert request.headers["Authorization"] == f"bearer {installed[sid]}"
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, json={})

    client_type = httpx.AsyncClient
    def client(**options):
        options.setdefault("trust_env", False)
        return client_type(**options, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "AsyncClient", client)
    logs = []
    asyncio.run(manager._async_deploy(
        job.deploy_id, None, "http://model.invalid/v1", "fixture-model-credential",
        "fixture-model", 60, logs.append, num_sandboxes,
    ))
    assert job.status == "completed"
    assert len(installed) == num_sandboxes
    assert set(installed.values()) == {job._gateway_token}
    assert not is_weak_openclaw_gateway_token(job._gateway_token)
    assert "${" not in job._gateway_token
    if configured_token and configured_token != "OPENCLAW":
        assert job._gateway_token == configured_token
    for sid in installed:
        assert manager._gateway_token_for_sandbox(sid) == job._gateway_token
    assert len([path for method, path in calls if path.endswith("/models")]) == num_sandboxes
    assert all(method == "GET" for method, path in calls)
    assert job._gateway_token not in json.dumps(job.to_dict())
    assert job._gateway_token not in "\n".join(logs)


@pytest.mark.parametrize("route", ["existing", "legacy_wait"])
@pytest.mark.parametrize("pool", [False, True])
def test_existing_deployment_hands_authentication_to_evaluation(
    tmp_path, monkeypatch, subject, route, pool,
):
    from alphadiana.services.evaluation.sandbox_manager import DeployJob

    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    deployed = DeployJob("existing")
    deployed.status = "completed"
    deployed.api_base = "http://fixture.invalid/v1"
    deployed._gateway_token = "fixture-existing-gateway-credential"
    if pool:
        deployed.gateway_pool = [deployed.api_base, "http://second.invalid/v1"]
    service.sandbox_manager._deploy_jobs[deployed.deploy_id] = deployed
    config = {"gateway_pool": deployed.gateway_pool} if pool else {"api_base": deployed.api_base}
    calls = []

    def probe(api_base, *, gateway_token):
        calls.append((api_base, gateway_token))
        return gateway_token == deployed._gateway_token

    monkeypatch.setattr(service.job_manager, "_probe_gateway", probe)
    req = CreateJobRequest(
        run_id="run", agent_name="openclaw", benchmark_name="deployment_fixture",
        scorer_name="numeric", agent_config=config if route == "existing" else {},
    )
    try:
        if route == "existing":
            job = service.create_job(req)
        else:
            job = service.job_manager.create_job_after_deploy(
                req, service.sandbox_manager, deployed.deploy_id,
            )
        job = join(service, job.job_id)
        assert job.status == "completed", job.error
        assert calls == [(deployed.api_base, deployed._gateway_token)]
        assert subject[0][1]["gateway_token"] == deployed._gateway_token
        assert deployed._gateway_token not in json.dumps(job.model_dump())
        if route == "legacy_wait":
            return
        resumed = service.resume_job(job.job_id)
        resumed = join(service, resumed.job_id)
        assert resumed.status == "completed", resumed.error
        assert calls == [(deployed.api_base, deployed._gateway_token)] * 2
        setups = [config for event, config in subject if event == "setup"]
        assert len(setups) == 2
        assert all(config["gateway_token"] == deployed._gateway_token for config in setups)
        assert deployed._gateway_token not in json.dumps(resumed.model_dump())

        # A restart loses in-memory credentials; never send the persisted mask.
        if route == "existing":
            from alphadiana.services.evaluation.service import DashboardError

            service.sandbox_manager._deploy_jobs.clear()
            with pytest.raises(DashboardError, match="masked gateway token"):
                service.resume_job(resumed.job_id)
            assert len(calls) == 2
    finally:
        service.close(timeout=10)


@pytest.mark.parametrize("second_endpoint", ["managed", "unowned"])
def test_automatic_authentication_rejects_mixed_gateway_pools(
    tmp_path, second_endpoint,
):
    from alphadiana.services.evaluation.sandbox_manager import DeployJob
    from alphadiana.services.evaluation.service import DashboardError

    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    try:
        for name in ("first", "second"):
            job = DeployJob(name)
            job.status = "completed"
            job.api_base = f"http://{name}.invalid/v1"
            job._gateway_token = f"fixture-{name}-gateway-credential"
            service.sandbox_manager._deploy_jobs[name] = job
        req = CreateJobRequest(
            agent_name="openclaw", benchmark_name="deployment_fixture",
            agent_config={
                "api_base": "http://first.invalid/v1",
                "gateway_pool": [
                    "http://first.invalid/v1",
                    f"http://{'second' if second_endpoint == 'managed' else 'unowned'}.invalid/v1",
                ],
            },
        )
        with pytest.raises(DashboardError, match="mixed gateway pool"):
            service.create_job(req)
        assert service.job_manager._threads == {}
        assert "gateway_token" not in req.agent_config
        req.agent_config["gateway_token"] = "fixture-explicit-pool-credential"
        service._restore_managed_gateway_auth(req)
        assert req.agent_config["gateway_token"] == "fixture-explicit-pool-credential"

        # A pool takes precedence over a separate, owned api_base.
        req.agent_config = {
            "api_base": "http://first.invalid/v1",
            "gateway_pool": ["http://unowned.invalid/v1"],
        }
        service._restore_managed_gateway_auth(req)
        assert "gateway_token" not in req.agent_config
    finally:
        service.close(timeout=10)
