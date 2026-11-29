"""Service history has one owner; durable admission precedes worker dispatch."""

import json
import os
import select
import subprocess
import sys
import threading

import pytest
from alphacore.storage import LeaseBusyError

from alphadiana.services.evaluation.job_manager import JobManager
from alphadiana.services.evaluation.models import CreateJobRequest


def request(run_id="one"):
    return CreateJobRequest(
        run_id=run_id, agent_name="direct_llm", benchmark_name="aime"
    )


@pytest.mark.parametrize("after_deploy", [False, True])
@pytest.mark.parametrize("failure_path", [".jobs.json.tmp", ".job_logs"])
def test_failed_admission_never_dispatches_or_retains_in_memory_request(
    tmp_path, monkeypatch, after_deploy, failure_path
):
    manager = JobManager(str(tmp_path))
    obstacle = tmp_path / failure_path
    if failure_path == ".job_logs":
        obstacle.write_text("not a directory")
    else:
        obstacle.mkdir()
    monkeypatch.setattr(
        threading.Thread,
        "start",
        lambda *args: pytest.fail("worker admitted without persistence"),
    )
    try:
        with pytest.raises(OSError):
            if after_deploy:
                manager.create_job_after_deploy(request(), object(), "deployment")
            else:
                manager.create_job(request())
        assert manager.list_jobs() == []
        assert manager._threads == manager._cancel_events == {}
        assert not (tmp_path / ".jobs.json").exists()
    finally:
        if obstacle.is_dir():
            obstacle.rmdir()
        else:
            obstacle.unlink()
        manager.close()


@pytest.mark.parametrize("content", ["{broken", "{}", '[{"job_id":"incomplete"}]'])
def test_corrupt_history_is_preserved_and_failed_constructor_releases_owner(
    tmp_path, content
):
    history = tmp_path / ".jobs.json"
    history.write_text(content)
    with pytest.raises(RuntimeError, match="original bytes preserved"):
        JobManager(str(tmp_path))
    assert history.read_text() == content
    # Operator explicitly repairs the fixture; acquisition proves no leaked lease.
    history.write_text("[]")
    repaired = JobManager(str(tmp_path))
    repaired.close()


OWNER = r"""
from pathlib import Path
import sys, alphadiana
from alphadiana.services.evaluation.job_manager import JobManager
assert Path(alphadiana.__file__).resolve() == Path(sys.argv[2]).resolve()
manager = JobManager(sys.argv[1])
try:
    print('OWNED', flush=True)
    if sys.stdin.readline().strip() != 'close':
        raise RuntimeError('owner not released')
finally:
    manager.close()
"""


def test_actual_other_service_process_cannot_load_or_overwrite_owned_history(tmp_path):
    import alphadiana

    output = tmp_path / "results"
    with (tmp_path / "owner.log").open("w") as log:
        child = subprocess.Popen(
            [sys.executable, "-B", "-c", OWNER, str(output), alphadiana.__file__],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        )
        try:
            assert select.select([child.stdout], [], [], 10)[0], "owner did not start"
            assert child.stdout.readline().strip() == "OWNED"
            alias = tmp_path / "alias"
            alias.symlink_to(output, target_is_directory=True)
            with pytest.raises(LeaseBusyError):
                JobManager(str(alias))
            assert not (output / ".jobs.json").exists()
            child.stdin.write("close\n")
            child.stdin.flush()
            assert child.wait(10) == 0
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(5)
            child.stdin.close()
            child.stdout.close()
    successor = JobManager(str(output))
    successor.close()
    assert (output / ".jobs.lock").exists()


def test_close_retains_owner_until_actual_worker_drains_and_refuses_new_admission(
    tmp_path, monkeypatch
):
    manager = JobManager(str(tmp_path))
    entered, release, exited = threading.Event(), threading.Event(), threading.Event()

    def worker(job_id, run_id, req):
        # Request is readable from disk before any worker side effect.
        rows = json.loads((tmp_path / ".jobs.json").read_text())
        assert rows[0]["job_id"] == job_id
        entered.set()
        assert release.wait(10), "worker not released"
        exited.set()

    monkeypatch.setattr(manager, "_run_job", worker)
    job = manager.create_job(request())
    try:
        assert entered.wait(10)
        with pytest.raises(TimeoutError, match="not drained"):
            manager.close(timeout=0)
        assert not exited.is_set()
        assert job.status == "cancelled" and job.worker_state == "draining"
        assert manager._cancel_events[job.job_id].is_set()
        with pytest.raises(LeaseBusyError):
            JobManager(str(tmp_path))
        with pytest.raises(RuntimeError, match="draining"):
            manager.create_job(request("other"))
        with pytest.raises(ValueError, match="not drained"):
            manager.remove_job(job.job_id)
    finally:
        release.set()
        manager.close(timeout=10)
    assert exited.is_set() and job.worker_state == "drained"
    manager.close()
    with pytest.raises(RuntimeError, match="closed"):
        manager.create_job(request("closed"))
    restored = JobManager(str(tmp_path))
    try:
        assert restored.get_job(job.job_id).worker_state == "drained"
        assert restored.get_job(job.job_id).status == "cancelled"
    finally:
        restored.close()


def test_cancel_write_failure_does_not_claim_cancellation_or_signal_worker(
    tmp_path, monkeypatch
):
    manager = JobManager(str(tmp_path))
    entered, release = threading.Event(), threading.Event()

    def worker(*args):
        entered.set()
        assert release.wait(10)

    monkeypatch.setattr(manager, "_run_job", worker)
    job = manager.create_job(request())
    obstacle = tmp_path / ".jobs.json.tmp"
    try:
        assert entered.wait(10)
        obstacle.mkdir()
        previous = (job.status, job.worker_state)
        with pytest.raises(OSError):
            manager.cancel_job(job.job_id)
        assert (job.status, job.worker_state) == previous
        assert not manager._cancel_events[job.job_id].is_set()
    finally:
        obstacle.rmdir()
        release.set()
        manager.close(timeout=10)


def test_recovered_cancelled_worker_is_unknown_without_changing_legacy_status(tmp_path):
    path = tmp_path / ".jobs.json"
    path.write_text(
        json.dumps(
            [
                {
                    "job_id": "old",
                    "run_id": "old",
                    "status": "cancelled",
                    "worker_state": "draining",
                }
            ]
        )
    )
    manager = JobManager(str(tmp_path))
    try:
        job = manager.get_job("old")
        assert job.status == "cancelled" and job.worker_state == "unknown"
        assert manager._threads == {}
    finally:
        manager.close()


def test_worker_start_failure_retains_admitted_request_without_dispatch(
    tmp_path, monkeypatch
):
    manager = JobManager(str(tmp_path))
    original = RuntimeError("thread start refused")

    def fail_start(self):
        raise original

    monkeypatch.setattr(threading.Thread, "start", fail_start)
    try:
        with pytest.raises(RuntimeError) as caught:
            manager.create_job(request())
        assert caught.value is original
        job = manager.list_jobs()[0]
        assert job.status == "failed" and job.worker_state == "drained"
        assert manager._threads == {}
        rows = json.loads((tmp_path / ".jobs.json").read_text())
        assert rows[0]["original_request"]["run_id"] == "one"
    finally:
        manager.close()


def test_failure_to_record_worker_start_refuses_target_and_keeps_failure_evidence(
    tmp_path, monkeypatch
):
    manager = JobManager(str(tmp_path))
    original = manager._persist_jobs
    writes = 0

    def fail_running_snapshot():
        nonlocal writes
        writes += 1
        if writes == 2:
            raise OSError("worker start snapshot unavailable")
        original()

    monkeypatch.setattr(manager, "_persist_jobs", fail_running_snapshot)
    monkeypatch.setattr(
        manager, "_run_job", lambda *a: pytest.fail("unrecorded worker ran")
    )
    try:
        job = manager.create_job(request())
        manager._threads[job.job_id].join(10)
        assert not manager._threads[job.job_id].is_alive()
        assert job.status == "failed" and job.worker_state == "drained"
        assert "worker start snapshot unavailable" in job.error
        assert (
            json.loads((tmp_path / ".jobs.json").read_text())[0]["error"] == job.error
        )
    finally:
        manager.close(timeout=10)


def test_cancel_blocks_same_run_until_drain_without_blocking_other_runs(tmp_path, monkeypatch):
    manager = JobManager(str(tmp_path))
    entered = {name: threading.Event() for name in ("one", "other")}
    release = {name: threading.Event() for name in entered}

    def worker(_job_id, run_id, _request):
        entered[run_id].set()
        assert release[run_id].wait(10), f"worker {run_id} not released"

    monkeypatch.setattr(manager, "_run_job", worker)
    try:
        first = manager.create_job(request("one"))
        first_worker = manager._threads[first.job_id]
        assert entered["one"].wait(5)
        assert manager.cancel_job(first.job_id)
        assert (first.status, first.worker_state) == ("cancelled", "draining")
        with pytest.raises(ValueError, match="run one already active"):
            manager.create_job(request("one"))

        other = manager.create_job(request("other"))
        assert entered["other"].wait(5)
        assert first_worker.is_alive()
        release["one"].set()
        first_worker.join(timeout=5)
        assert not first_worker.is_alive()
        assert first.worker_state == "drained"

        retry = manager.create_job(request("one"))
        assert retry.job_id != first.job_id
        assert manager._threads[other.job_id].is_alive()
    finally:
        for event in release.values():
            event.set()
        manager.close(timeout=10)


@pytest.mark.parametrize("after_deploy", [False, True])
def test_admission_and_worker_share_the_canonical_run_id(
    tmp_path, monkeypatch, after_deploy
):
    manager = JobManager(str(tmp_path))
    entered, release = threading.Event(), threading.Event()
    worker_ids = []

    def worker(_job_id, run_id, _request, **_kwargs):
        worker_ids.append(run_id)
        entered.set()
        assert release.wait(10)

    monkeypatch.setattr(manager, "_run_job", worker)
    try:
        req = request("group/run")
        if after_deploy:
            job = manager.create_job_after_deploy(
                req, object(), "deployment", deployment_options={}
            )
        else:
            job = manager.create_job(req)
        assert entered.wait(5)
        assert worker_ids == ["group_run"]
        assert job.run_id == "group_run"
        assert json.loads((tmp_path / ".jobs.json").read_text())[0]["run_id"] == "group_run"
        with pytest.raises(ValueError, match="run group_run already active"):
            manager.create_job(request("group_run"))
    finally:
        release.set()
        manager.close(timeout=10)


def test_legacy_job_history_recovers_results_from_the_canonical_run(tmp_path):
    job = {
        "job_id": "old",
        "run_id": "group/run",
        "status": "running",
        "agent": "direct_llm",
        "benchmark": "aime",
        "model": "",
        "created_at": "2026-11-26T00:00:00+00:00",
        "total_tasks": 1,
    }
    history = tmp_path / ".jobs.json"
    history.write_text(json.dumps([job]))
    record = {
        "task_id": "one",
        "correct": True,
        "score": 1.0,
        "score_status": "valid_scored",
    }
    (tmp_path / "group_run.jsonl").write_text(json.dumps(record) + "\n")

    manager = JobManager(str(tmp_path))
    try:
        restored = manager.get_job("old")
        assert (restored.run_id, restored.status, restored.progress) == (
            "group_run",
            "completed",
            1,
        )
    finally:
        manager.close()


def test_job_log_omits_agent_configuration_values(tmp_path, monkeypatch):
    from alphadiana.workflows import runner

    def fail_setup(*_args, **_kwargs):
        raise RuntimeError("fixture setup failed")

    monkeypatch.setattr(runner, "Runner", fail_setup)
    req = request()
    req.agent_config = {
        "gateway_token": "fixture-gateway-secret",
        "env": {"nested_token": "fixture-nested-secret"},
    }
    manager = JobManager(str(tmp_path))
    try:
        job = manager.create_job(req)
        worker = manager._threads[job.job_id]
        worker.join(timeout=10)
        assert not worker.is_alive()
        log = manager.get_raw_log_content(job.job_id)
        assert "fixture setup failed" in log
        assert "fixture-gateway-secret" not in log
        assert "fixture-nested-secret" not in log
        assert "Agent config fields: env, gateway_token" in log
    finally:
        manager.close(timeout=10)
