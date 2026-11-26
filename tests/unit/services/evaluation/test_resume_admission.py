"""A failed resumed request must retain the previous durable request and logs."""

import copy
import io
import json
import threading

import pytest

from alphadiana.services.evaluation.models import CreateJobRequest, JobStatus
from alphadiana.services.evaluation.service import DashboardService


def seed(service):
    manager = service.job_manager
    old = JobStatus(
        job_id="previous",
        run_id="run",
        status="failed",
        worker_state="drained",
        original_request={
            "run_id": "run",
            "agent_name": "direct_llm",
            "benchmark_name": "aime",
            "agent_config": {"api_key": "masked...credential"},
            "metadata": {"_env_refs": {"api_key": "$RESUME_KEY"}},
        },
    )
    manager._jobs[old.job_id] = old
    manager._job_logs[old.job_id] = io.StringIO("previous evidence\n")
    with manager._lock:
        manager._persist_jobs()
    return old


def test_resume_log_setup_failure_preserves_original_history_request_and_logs(
    tmp_path, monkeypatch
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    old = seed(service)
    previous = copy.deepcopy(old.original_request)
    history = tmp_path / "results/.jobs.json"
    before = history.read_bytes()
    obstacle = tmp_path / "results/.job_logs"
    obstacle.write_text("not a log directory")
    monkeypatch.setattr(
        service, "resolve_env_ref", lambda value: "resolved-private-value"
    )
    monkeypatch.setattr(
        threading.Thread, "start", lambda self: pytest.fail("unexpected dispatch")
    )
    try:
        with pytest.raises(OSError):
            service.resume_job(old.job_id)
        assert history.read_bytes() == before
        assert service.job_manager.get_job(old.job_id) is old
        assert old.original_request == previous
        assert (
            service.job_manager.get_raw_log_content(old.job_id) == "previous evidence\n"
        )
        assert service.job_manager._threads == {}
    finally:
        obstacle.unlink()
        service.close()


def test_resume_persist_failure_preserves_old_record_before_any_dispatch(
    tmp_path, monkeypatch
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    old = seed(service)
    history = tmp_path / "results/.jobs.json"
    before = history.read_bytes()
    obstacle = tmp_path / "results/.jobs.json.tmp"
    obstacle.mkdir()
    monkeypatch.setattr(
        threading.Thread, "start", lambda self: pytest.fail("unexpected dispatch")
    )
    try:
        with pytest.raises(OSError):
            service.resume_job(old.job_id)
        assert history.read_bytes() == before
        assert service.job_manager.get_job(old.job_id) is old
        assert (
            service.job_manager.get_raw_log_content(old.job_id) == "previous evidence\n"
        )
        assert service.job_manager._threads == {}
    finally:
        obstacle.rmdir()
        service.close()


def test_resumed_worker_observes_atomic_replacement_and_unchanged_prior_request(
    tmp_path, monkeypatch
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    old = seed(service)
    previous = copy.deepcopy(old.original_request)
    observed = []

    def worker(job_id, run_id, req):
        rows = json.loads((tmp_path / "results/.jobs.json").read_text())
        observed.append((job_id, run_id, rows, req.redo_all))
        service.job_manager._update_job(job_id, status="completed")

    monkeypatch.setattr(
        service, "resolve_env_ref", lambda value: "resolved-private-value"
    )
    monkeypatch.setattr(service.job_manager, "_run_job", worker)
    try:
        new = service.resume_job(old.job_id)
        thread = service.job_manager._threads[new.job_id]
        thread.join(10)
        assert not thread.is_alive()
        assert len(observed) == 1
        job_id, run_id, rows, redo_all = observed[0]
        assert (job_id, run_id, redo_all) == (new.job_id, "run", False)
        assert len(rows) == 1 and rows[0]["job_id"] == new.job_id
        assert service.job_manager.get_job(old.job_id) is None
        assert old.original_request == previous
        assert "previous evidence" in service.job_manager.get_job_logs(new.job_id)
        assert "resolved-private-value" not in json.dumps(rows)
    finally:
        service.close(timeout=10)


@pytest.mark.parametrize("after_deploy", [False, True])
def test_replacement_requires_existing_same_run_and_nonactive_request(
    tmp_path, monkeypatch, after_deploy
):
    service = DashboardService(tmp_path / "results", tmp_path / "configs")
    manager = service.job_manager
    old = seed(service)
    monkeypatch.setattr(
        threading.Thread,
        "start",
        lambda self: pytest.fail("invalid replacement dispatched"),
    )

    def replace(run_id, previous):
        req = CreateJobRequest(
            run_id=run_id, agent_name="direct_llm", benchmark_name="aime"
        )
        if after_deploy:
            return manager.create_job_after_deploy(
                req, object(), "deploy", replace_job_id=previous
            )
        return manager.create_job(req, replace_job_id=previous)

    try:
        with pytest.raises(ValueError, match="no longer exists"):
            replace("run", "missing")
        with pytest.raises(ValueError, match="original run_id"):
            replace("other", old.job_id)
        old.status = "cancelled"
        with pytest.raises(ValueError, match="cannot resume"):
            replace("run", old.job_id)
        old.status = "running"
        with pytest.raises(ValueError, match="already active"):
            replace("run", old.job_id)
        assert manager.get_job(old.job_id) is old
        assert manager._threads == {}
    finally:
        old.status = "failed"
        service.close()
