"""Real process ownership protects admission and destructive service actions."""

import io
import json
import os
import select
import subprocess
import sys
import threading

import pytest

from alphacore.storage import LeaseBusyError
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.setup.components import (
    AgentRegistry,
    BenchmarkRegistry,
    register_builtin_components,
)
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent, AgentResponse


@pytest.fixture(autouse=True)
def close_created_managers(monkeypatch):
    from alphadiana.services.evaluation.job_manager import JobManager

    managers = []
    original = JobManager.__init__

    def initialize(self, *args, **kwargs):
        original(self, *args, **kwargs)
        managers.append(self)

    monkeypatch.setattr(JobManager, "__init__", initialize)
    yield
    for manager in managers:
        manager.close(timeout=5)


@pytest.fixture
def components(monkeypatch):
    register_builtin_components()
    events = []

    class Data(Benchmark):
        def load_tasks(self, config):
            return [BenchmarkTask("one", "Return two", "2")]

    class Subject(Agent):
        def setup(self, config):
            events.append("setup")

        def solve(self, task, sandbox=None):
            events.append("solve")
            return AgentResponse(answer="2")

        def teardown(self):
            events.append("teardown")

    monkeypatch.setitem(BenchmarkRegistry._registry, "ownership_fixture", Data)
    monkeypatch.setitem(AgentRegistry._registry, "ownership_fixture", Subject)
    return events


def config(root, run_id="shared", **kwargs):
    return ExperimentConfig(
        agent_name="ownership_fixture",
        agent_version="fixture",
        benchmark_name="ownership_fixture",
        scorer_name="numeric",
        run_id=run_id,
        output_dir=str(root),
        task_retries=0,
        **kwargs,
    )


OWNER = r"""
import sys
from pathlib import Path
import alphadiana
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent, AgentResponse
assert Path(alphadiana.__file__).resolve() == Path(sys.argv[2]).resolve()
class Data(Benchmark):
    def load_tasks(self, config): return [BenchmarkTask("one", "Return two", "2")]
class Subject(Agent):
    def setup(self, config): pass
    def solve(self, task, sandbox=None):
        print("ENTERED", flush=True)
        if sys.stdin.readline().strip() != "finish":
            raise RuntimeError("owner was not released")
        return AgentResponse(answer="2")
AgentRegistry.register("ownership_fixture", Subject)
BenchmarkRegistry.register("ownership_fixture", Data)
r = Runner(ExperimentConfig(agent_name="ownership_fixture", agent_version="fixture",
    benchmark_name="ownership_fixture", scorer_name="numeric", task_retries=0,
    output_dir=sys.argv[1], run_id="shared"))
try:
    r.setup()
    r.run()
finally:
    r.teardown()
"""


def test_live_process_refuses_duplicate_and_resume_preserves_completed_sample(
    tmp_path, components
):
    import alphadiana

    output = tmp_path / "results"
    log = (tmp_path / "owner.log").open("w")
    child = subprocess.Popen(
        [sys.executable, "-B", "-c", OWNER, str(output), alphadiana.__file__],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=log,
        text=True,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    try:
        assert select.select([child.stdout], [], [], 15)[0], "owner did not enter solve"
        assert child.stdout.readline().strip() == "ENTERED"
        alias = tmp_path / "results-alias"
        alias.symlink_to(output, target_is_directory=True)
        duplicate = Runner(config(alias))
        with pytest.raises(LeaseBusyError):
            duplicate.setup()
        duplicate.teardown()
        assert components == []  # Refused before setup or task side effects.
        assert not (output / "shared.jsonl").exists()
        child.stdin.write("finish\n")
        child.stdin.flush()
        assert child.wait(timeout=15) == 0
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        child.stdin.close()
        child.stdout.close()
        log.close()
    path = output / "shared.jsonl"
    before = path.read_bytes()
    records = [json.loads(line) for line in before.splitlines()]
    assert [
        (row["task_id"], row["sample_index"], row["score_status"]) for row in records
    ] == [("one", 0, "valid_scored")]
    resumed = Runner(config(output))
    try:
        resumed.setup()
        resumed.run()
    finally:
        resumed.teardown()
    assert components == ["setup", "teardown"]
    assert path.read_bytes() == before


def test_independent_runs_and_idempotent_ownership(tmp_path):
    first, other = Runner(config(tmp_path)), Runner(config(tmp_path, "other"))
    try:
        first.acquire_run()
        first.acquire_run()
        other.acquire_run()
        first.config.run_id = "changed"
        with pytest.raises(RuntimeError, match="ownership changed"):
            first.acquire_run()
    finally:
        first.teardown()
        first.teardown()
        other.teardown()
    assert sorted(p.name for p in (tmp_path / ".run-leases").iterdir()) == [
        "other.lock",
        "shared.lock",
    ]
    successor = Runner(config(tmp_path))
    successor.acquire_run()
    successor.teardown()


@pytest.mark.parametrize(
    "error", [OSError("result initialization failed"), KeyboardInterrupt()]
)
def test_setup_failure_closes_components_and_releases_lease(
    tmp_path, components, monkeypatch, error
):
    from alphadiana.workflows import runner as module

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(module, "ResultStore", fail)
    failed = Runner(config(tmp_path))
    with pytest.raises(type(error)) as caught:
        failed.setup()
    assert caught.value is error
    failed.teardown()
    assert components == ["setup", "teardown"]
    successor = Runner(config(tmp_path))
    successor.acquire_run()
    successor.teardown()


def manager_job(tmp_path, **kwargs):
    from alphadiana.services.evaluation.job_manager import JobManager
    from alphadiana.services.evaluation.models import CreateJobRequest, JobStatus

    manager = JobManager(str(tmp_path / "results"), str(tmp_path / "configs"))
    request = CreateJobRequest(
        run_id="shared",
        agent_name="ownership_fixture",
        benchmark_name="ownership_fixture",
        scorer_name="numeric",
        **kwargs,
    )
    manager._jobs["job"] = JobStatus(job_id="job", run_id="shared", status="pending")
    manager._job_logs["job"] = io.StringIO()
    return manager, request


@pytest.mark.parametrize("requested_id", ["shared", "nested/run"])
def test_service_refuses_redo_before_replacing_results_or_config(
    tmp_path, components, requested_id
):
    manager, request = manager_job(tmp_path, redo_all=True)
    request.run_id = requested_id
    output = tmp_path / "results"
    owner = Runner(config(output, requested_id))
    owner.acquire_run()
    try:
        result = output / f"{owner.config.run_id}.jsonl"
        result.write_text(
            '{"task_id":"one","sample_index":0,"score_status":"valid_scored"}\n'
        )
        before = result.read_bytes()
        manager._run_job("job", requested_id, request)
        assert manager._jobs["job"].status == "failed"
        assert "another owner holds the file lease" in manager._jobs["job"].error
        assert result.read_bytes() == before
        assert not (tmp_path / "configs").exists()
        assert components == []
        with pytest.raises(LeaseBusyError):
            Runner(config(output, requested_id)).acquire_run()
    finally:
        owner.teardown()


@pytest.mark.parametrize("early_exit", ["cancelled", "gateway"])
def test_service_early_exit_releases_run_after_component_cleanup(
    tmp_path, components, monkeypatch, early_exit
):
    manager, request = manager_job(tmp_path)
    subject = AgentRegistry.get("ownership_fixture")
    original = subject.setup

    def setup(instance, settings):
        original(instance, settings)
        if early_exit == "cancelled":
            manager.cancel_job("job")

    monkeypatch.setattr(subject, "setup", setup)
    if early_exit == "gateway":
        monkeypatch.setitem(AgentRegistry._registry, "openclaw", subject)
        request.agent_name = "openclaw"
        request.agent_config = {"api_base": "http://127.0.0.1:1"}
        monkeypatch.setattr(manager, "_probe_gateway", lambda url: False)
    manager._run_job("job", "shared", request)
    assert manager._jobs["job"].status == (
        "cancelled" if early_exit == "cancelled" else "failed"
    )
    assert components == ["setup", "teardown"]
    successor = Runner(config(tmp_path / "results"))
    successor.acquire_run()
    successor.teardown()


def test_cancelled_service_keeps_lease_until_inflight_task_drains(
    tmp_path, components, monkeypatch
):
    manager, request = manager_job(tmp_path)
    entered, finish = threading.Event(), threading.Event()
    subject = AgentRegistry.get("ownership_fixture")
    original = subject.solve

    def solve(instance, task, sandbox=None):
        entered.set()
        assert finish.wait(timeout=10), "test did not release the in-flight task"
        return original(instance, task, sandbox)

    monkeypatch.setattr(subject, "solve", solve)
    thread = threading.Thread(target=manager._run_job, args=("job", "shared", request))
    thread.start()
    try:
        assert entered.wait(timeout=10)
        assert manager.cancel_job("job")
        assert manager._jobs["job"].status == "cancelled"
        with pytest.raises(LeaseBusyError):
            Runner(config(tmp_path / "results")).setup()
        assert components == ["setup"]
    finally:
        finish.set()
        thread.join(timeout=10)
    assert not thread.is_alive()
    assert manager._jobs["job"].status == "cancelled"
    assert components == ["setup", "solve", "teardown"]
    successor = Runner(config(tmp_path / "results"))
    successor.acquire_run()
    successor.teardown()


def test_service_redo_uses_the_leased_normalized_name(tmp_path, components):
    manager, request = manager_job(tmp_path, redo_all=True)
    request.run_id = "nested/run"
    output = tmp_path / "results"
    output.mkdir(exist_ok=True)
    result = output / "nested_run.jsonl"
    result.write_text(
        '{"task_id":"old","sample_index":0,"score_status":"valid_scored"}\n'
    )
    manager._run_job("job", request.run_id, request)
    assert manager._jobs["job"].status == "completed"
    assert components == ["setup", "solve", "teardown"]
    records = [json.loads(line) for line in result.read_text().splitlines()]
    assert [(row["task_id"], row["sample_index"]) for row in records] == [("one", 0)]
    assert (tmp_path / "configs/nested_run.yaml").is_file()
    assert not (tmp_path / "configs/nested").exists()


@pytest.mark.parametrize("operation", ["acquire_run", "setup", "run"])
def test_closed_runner_cannot_reacquire_or_dispatch(tmp_path, components, operation):
    closed = Runner(config(tmp_path))
    closed.setup()
    closed.teardown()
    assert components == ["setup", "teardown"]
    with pytest.raises(RuntimeError, match="Runner is closed"):
        getattr(closed, operation)()
    closed.teardown()
    assert components == ["setup", "teardown"]
    successor = Runner(config(tmp_path))
    successor.acquire_run()
    successor.teardown()


def test_service_tilde_output_replaces_the_canonical_result_file(
    tmp_path, components, monkeypatch
):
    from pathlib import Path

    from alphadiana.services.evaluation.job_manager import JobManager
    from alphadiana.services.evaluation.models import CreateJobRequest, JobStatus

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    manager = JobManager("~/results", str(tmp_path / "configs"))
    manager._jobs["job"] = JobStatus(job_id="job", run_id="shared", status="pending")
    manager._job_logs["job"] = io.StringIO()
    request = CreateJobRequest(
        run_id="shared",
        agent_name="ownership_fixture",
        benchmark_name="ownership_fixture",
        scorer_name="numeric",
        redo_all=True,
    )
    output = home / "results"
    output.mkdir(exist_ok=True)
    result = output / "shared.jsonl"
    result.write_text(
        '{"task_id":"old","sample_index":0,"score_status":"valid_scored"}\n'
    )
    manager._run_job("job", "shared", request)
    assert manager._jobs["job"].status == "completed"
    assert components == ["setup", "solve", "teardown"]
    assert [
        json.loads(line)["task_id"] for line in result.read_text().splitlines()
    ] == ["one"]
    assert (output / ".run-leases/shared.lock").is_file()
    assert not Path("~/results/shared.jsonl").exists()
    assert (tmp_path / "configs/shared.yaml").is_file()
