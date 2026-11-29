"""A free run lease does not authorize replay of an uncommitted subject effect."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.results.attempts import (
    AttemptAdmissionError,
    AttemptAuthority,
    TrackedRedoError,
    UncertainAttemptError,
)
from alphadiana.results.reader import load_jsonl_records
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


@pytest.fixture
def subject(monkeypatch):
    events = []

    class Data(Benchmark):
        def load_tasks(self, config):
            return [
                BenchmarkTask(name, "Return two", "2")
                for name in config.get("tasks", ["one"])
            ]

    class Subject(Agent):
        def setup(self, config):
            events.append("setup")
            self.fail_first = config.get("fail_first", False)

        def solve(self, task, sandbox=None):
            events.append(task.task_id)
            if self.fail_first:
                self.fail_first = False
                raise ValueError("recorded subject failure")
            return AgentResponse(answer="2")

    monkeypatch.setitem(BenchmarkRegistry._registry, "attempt_fixture", Data)
    monkeypatch.setitem(AgentRegistry._registry, "attempt_fixture", Subject)
    return events


def configuration(root, **overrides):
    values = dict(
        agent_name="attempt_fixture",
        agent_version="fixture",
        benchmark_name="attempt_fixture",
        scorer_name="numeric",
        task_retries=2,
        run_id="run",
        output_dir=str(root),
    )
    values.update(overrides)
    return ExperimentConfig(**values)


def evaluate(config):
    runner = Runner(config)
    try:
        runner.setup()
        return runner.run()
    finally:
        runner.teardown()


CRASHING_SUBJECT = r"""
import os,sys
from pathlib import Path
import alphadiana
from alphadiana.benchmarks.base import Benchmark,BenchmarkTask
from alphadiana.workflows.setup.components import AgentRegistry,BenchmarkRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent
assert Path(alphadiana.__file__).resolve() == Path(sys.argv[2]).resolve()
class Data(Benchmark):
    def load_tasks(self,config):return [BenchmarkTask('one','Return two','2')]
class Subject(Agent):
    def setup(self,config):pass
    def solve(self,task,sandbox=None):
        with (Path(sys.argv[1])/'effect').open('a') as handle:
            handle.write('effect\n');handle.flush();os.fsync(handle.fileno())
        os._exit(23)
AgentRegistry.register('attempt_fixture',Subject)
BenchmarkRegistry.register('attempt_fixture',Data)
r=Runner(ExperimentConfig(run_id='run',output_dir=sys.argv[1],
    agent_name='attempt_fixture',agent_version='fixture',benchmark_name='attempt_fixture',
    scorer_name='numeric',task_retries=0))
r.setup();r.run()
"""


def test_dead_owner_with_real_effect_refuses_resume_before_setup(tmp_path, subject):
    import alphadiana

    child = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            CRASHING_SUBJECT,
            str(tmp_path),
            alphadiana.__file__,
        ],
        capture_output=True,
        text=True,
        timeout=15,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    assert child.returncode == 23, child.stdout + child.stderr
    assert not (tmp_path / "run.jsonl").exists()
    admissions = list((tmp_path / "run/attempt_admissions").glob("*.json"))
    assert len(admissions) == 1
    before = admissions[0].read_bytes()
    attempt_id = json.loads(before)["attempt_id"]
    for _ in range(2):
        with pytest.raises(UncertainAttemptError) as caught:
            evaluate(configuration(tmp_path))
        assert caught.value.attempt_ids == (attempt_id,)
    assert subject == []
    assert (tmp_path / "effect").read_text() == "effect\n"
    assert admissions[0].read_bytes() == before
    # A separately named run is an explicit new evaluation, not recovery.
    assert evaluate(configuration(tmp_path, run_id="new-run")).accuracy == 1
    assert subject == ["setup", "one"]


def test_required_admission_write_failure_never_dispatches_or_retries(
    tmp_path, subject, monkeypatch
):
    runner = Runner(configuration(tmp_path))
    runner.setup()
    try:

        def fail_sync(fd):
            raise OSError("injected required admission flush failure")

        with monkeypatch.context() as patch:
            patch.setattr("alphadiana.results.attempts.os.fsync", fail_sync)
            with pytest.raises(AttemptAdmissionError, match="subject not dispatched"):
                runner.run()
    finally:
        runner.teardown()
    assert subject == ["setup"]
    admissions = list((tmp_path / "run/attempt_admissions").glob("*.json"))
    assert len(admissions) == 1
    before = admissions[0].read_bytes()
    with pytest.raises(UncertainAttemptError):
        evaluate(configuration(tmp_path))
    assert admissions[0].read_bytes() == before
    assert subject == ["setup"]


def test_result_write_failure_preserves_uncertainty_without_task_retry(
    tmp_path, subject, monkeypatch
):
    runner = Runner(configuration(tmp_path))
    try:
        runner.setup()
        original = runner.agent.solve

        def solve(task, sandbox=None):
            response = original(task, sandbox)
            # Inject after checkpoint reading and the actual subject effect.
            # Both success/error writes hit this real canonical path fault.
            Path(runner.result_store.path).mkdir()
            return response

        monkeypatch.setattr(runner.agent, "solve", solve)
        with pytest.raises(UncertainAttemptError) as caught:
            runner.run()
        assert len(caught.value.attempt_ids) == 1
    finally:
        runner.teardown()
    assert subject == ["setup", "one"]
    with pytest.raises(UncertainAttemptError, match="history is unreadable"):
        evaluate(configuration(tmp_path))
    assert subject == ["setup", "one"]


def test_terminal_rows_bind_unique_attempts_and_preserve_explicit_retry(
    tmp_path, subject
):
    assert (
        evaluate(configuration(tmp_path, agent_config={"fail_first": True})).accuracy
        == 1
    )
    rows = load_jsonl_records(tmp_path / "run.jsonl")
    assert [row["score_status"] for row in rows] == ["runtime_error", "valid_scored"]
    assert len({row["attempt_id"] for row in rows}) == 2
    assert all(
        (row["run_id"], row["task_id"], row["sample_index"]) == ("run", "one", 0)
        for row in rows
    )
    before = (tmp_path / "run.jsonl").read_bytes()
    assert evaluate(configuration(tmp_path)).accuracy == 1
    assert subject == ["setup", "one", "one", "setup"]
    assert (tmp_path / "run.jsonl").read_bytes() == before


def test_jsonl_close_failure_does_not_append_an_error_or_replay(
    tmp_path, subject, monkeypatch
):
    import builtins
    from alphadiana.results import store as module

    path = tmp_path / "run.jsonl"
    writes = []

    class FailedClose:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            return self.handle

        def __exit__(self, *args):
            self.handle.close()
            raise OSError("injected close failure after actual JSONL write")

    def open_result(file, mode="r", **kwargs):
        handle = builtins.open(file, mode, **kwargs)
        if Path(file) == path and mode == "a":
            writes.append(file)
            return FailedClose(handle)
        return handle

    with monkeypatch.context() as patch:
        patch.setattr(module, "open", open_result, raising=False)
        with pytest.raises(UncertainAttemptError):
            evaluate(configuration(tmp_path))
    assert len(writes) == 1
    assert subject == ["setup", "one"]
    rows = load_jsonl_records(path)
    assert len(rows) == 1 and rows[0]["score_status"] == "valid_scored"
    before = path.read_bytes()
    # Reopening can establish the retained complete row, never an assumed
    # non-start. The completed sample is then skipped by existing rules.
    assert evaluate(configuration(tmp_path)).accuracy == 1
    assert subject == ["setup", "one", "setup"]
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "task",
        "sample",
        "run",
        "duplicate",
        "truncated-admission",
        "invalid-admission",
    ],
)
def test_unattributable_history_is_preserved_and_refused_before_setup(
    tmp_path, subject, fault
):
    evaluate(configuration(tmp_path))
    path = tmp_path / "run.jsonl"
    row = json.loads(path.read_text())
    admission = next((tmp_path / "run/attempt_admissions").glob("*.json"))
    if fault == "missing":
        path.unlink()
    elif fault in {"task", "sample", "run"}:
        key, value = {
            "task": ("task_id", "another"),
            "sample": ("sample_index", 1),
            "run": ("run_id", "other"),
        }[fault]
        row[key] = value
        path.write_text(json.dumps(row) + "\n")
    elif fault == "duplicate":
        path.write_text(path.read_text() * 2)
    elif fault == "truncated-admission":
        admission.write_text('{"schema":')
    else:
        data = json.loads(admission.read_text())
        data["sample_index"] = True
        admission.write_text(json.dumps(data))
    before = {p: p.read_bytes() for p in (path, admission) if p.exists()}
    with pytest.raises(UncertainAttemptError):
        evaluate(configuration(tmp_path))
    assert subject == ["setup", "one"]
    assert {p: p.read_bytes() for p in before} == before


@pytest.mark.parametrize("route", ["direct", "service"])
def test_tracked_redo_refuses_before_setup_or_destructive_replacement(
    tmp_path, subject, route
):
    evaluate(configuration(tmp_path))
    path = tmp_path / "run.jsonl"
    before = path.read_bytes()
    if route == "direct":
        with pytest.raises(TrackedRedoError, match="distinct new run_id"):
            evaluate(configuration(tmp_path, redo_all=True))
    else:
        from alphadiana.services.evaluation.job_manager import JobManager
        from alphadiana.services.evaluation.models import CreateJobRequest, JobStatus

        manager = JobManager(str(tmp_path), str(tmp_path / "configs"))
        manager._jobs["redo"] = JobStatus(job_id="redo", run_id="run", status="pending")
        manager._job_logs["redo"] = io.StringIO()
        request = CreateJobRequest(
            run_id="run",
            agent_name="attempt_fixture",
            benchmark_name="attempt_fixture",
            scorer_name="numeric",
            redo_all=True,
        )
        try:
            manager._run_job("redo", "run", request)
            assert manager._jobs["redo"].status == "failed"
            assert "distinct new run_id" in manager._jobs["redo"].error
            assert not (tmp_path / "configs").exists()
        finally:
            manager.close()
    assert path.read_bytes() == before
    assert subject == ["setup", "one"]


def test_legacy_completed_rows_remain_readable_without_invented_admission(
    tmp_path, subject
):
    store = ResultStore(str(tmp_path), "run", run_metadata={"scorer_name": "numeric"})
    store.append(
        BenchmarkTask("one", "Return two", "2"),
        AgentResponse(answer="2"),
        ScoreResult(True, 1, "2", "2"),
    )
    before = Path(store.path).read_bytes()
    assert evaluate(configuration(tmp_path)).accuracy == 1
    assert subject == ["setup"]
    assert Path(store.path).read_bytes() == before
    assert not (tmp_path / "run/attempt_admissions").exists()
    AttemptAuthority(tmp_path, "run").check_recovery()
