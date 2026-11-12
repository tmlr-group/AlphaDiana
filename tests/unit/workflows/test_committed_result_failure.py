"""A failed derived view cannot authorize another subject attempt."""

import json
import threading
from pathlib import Path

import pytest

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.results.store import ResultStore, ResultViewWriteError
from alphadiana.scorer.base import ScoreResult


@pytest.fixture
def subject(monkeypatch):
    calls = []

    class Data(Benchmark):
        def load_tasks(self, config):
            return [BenchmarkTask("one", "Return two", "2")]

    class Subject(Agent):
        def setup(self, config):
            self.fail = config.get("fail", False)

        def solve(self, task, sandbox=None):
            calls.append(task.task_id)
            if self.fail:
                raise ValueError("original subject failure")
            return AgentResponse(answer="2")

    monkeypatch.setitem(BenchmarkRegistry._registry, "committed_fixture", Data)
    monkeypatch.setitem(AgentRegistry._registry, "committed_fixture", Subject)
    return calls


def configuration(root, **kwargs):
    return ExperimentConfig(
        agent_name="committed_fixture",
        agent_version="fixture",
        benchmark_name="committed_fixture",
        scorer_name="numeric",
        task_retries=1,
        run_id="committed",
        output_dir=str(root),
        **kwargs,
    )


@pytest.mark.parametrize("failed_subject", [False, True])
@pytest.mark.parametrize("recoverable_only", [False, True])
def test_committed_row_survives_mirror_failure_without_replay(
    tmp_path, subject, failed_subject, recoverable_only
):
    config = configuration(
        tmp_path,
        agent_config={"fail": failed_subject},
        task_retry_on_recoverable_only=recoverable_only,
    )
    runner = Runner(config)
    # A real filesystem conflict affects the derived view only.
    mirror = tmp_path / "committed" / "tasks"
    mirror.parent.mkdir(parents=True)
    mirror.write_text("blocked", encoding="utf-8")
    try:
        runner.setup()
        with pytest.raises(ResultViewWriteError) as caught:
            runner.run()
        assert isinstance(caught.value.__cause__, FileExistsError)
        assert caught.value.result_path == str(tmp_path / "committed.jsonl")
        assert (caught.value.task_id, caught.value.sample_index) == ("one", 0)
    finally:
        runner.teardown()
    assert subject == ["one"]
    path = tmp_path / "committed.jsonl"
    before = path.read_bytes()
    rows = [json.loads(line) for line in before.splitlines()]
    expected = "runtime_error" if failed_subject else "valid_scored"
    assert [row["score_status"] for row in rows] == [expected]
    if failed_subject:
        assert "original subject failure" in rows[0]["error"]["error"]
        assert runner.result_store.completed_sample_ids() == set()
    else:
        assert runner.result_store.completed_sample_ids() == {("one", 0)}
        mirror.unlink()
        resumed = Runner(config)
        try:
            resumed.setup()
            summary = resumed.run()
            assert summary.accuracy == 1
        finally:
            resumed.teardown()
        assert subject == ["one"]
        assert path.read_bytes() == before


@pytest.mark.parametrize("error_record", [False, True])
def test_failure_before_jsonl_commit_is_not_reported_as_committed(
    tmp_path, monkeypatch, error_record
):
    store = ResultStore(str(tmp_path), "precommit")
    original = OSError("archive unavailable before JSONL commit")

    def fail_archive(*args):
        raise original

    monkeypatch.setattr(store, "_archive_attempt", fail_archive)
    task = BenchmarkTask("one", "Return two", "2")
    with pytest.raises(OSError) as caught:
        if error_record:
            store.append_error(task, error={"error": "subject failure"})
        else:
            store.append(
                task, AgentResponse(answer="2"), ScoreResult(True, 1, "2", "2")
            )
    assert caught.value is original
    assert not Path(store.path).exists()


def test_concurrent_work_drains_before_committed_failure_surfaces(
    tmp_path, monkeypatch, subject
):
    entered = threading.Event()
    release = threading.Event()
    committed_failure = threading.Event()
    finished = threading.Event()

    class Data(Benchmark):
        def load_tasks(self, config):
            return [BenchmarkTask(name, "Return two", "2") for name in ("one", "two")]

    class Subject(Agent):
        def setup(self, config):
            pass

        def solve(self, task, sandbox=None):
            subject.append(task.task_id)
            if task.task_id == "two":
                entered.set()
                assert release.wait(10), "test did not release owned subject"
                finished.set()
            else:
                assert entered.wait(10), "second subject did not enter"
            return AgentResponse(answer="2")

    monkeypatch.setitem(BenchmarkRegistry._registry, "committed_fixture", Data)
    monkeypatch.setitem(AgentRegistry._registry, "committed_fixture", Subject)
    original = ResultStore._save_per_task_json

    def fail_one_view(self, task_id, record):
        if task_id == "one":
            committed_failure.set()
            raise OSError("injected derived write failure")
        return original(self, task_id, record)

    monkeypatch.setattr(ResultStore, "_save_per_task_json", fail_one_view)
    runner = Runner(configuration(tmp_path, max_concurrent=2))
    errors = []

    def execute():
        try:
            runner.run()
        except BaseException as exc:
            errors.append(exc)

    runner.setup()
    worker = threading.Thread(target=execute)
    try:
        worker.start()
        assert committed_failure.wait(10), "first subject did not commit"
        assert worker.is_alive() and not finished.is_set()
        release.set()
        worker.join(10)
        assert not worker.is_alive()
        assert finished.is_set()
        assert len(errors) == 1 and isinstance(errors[0], ResultViewWriteError)
    finally:
        release.set()
        worker.join(10)
        runner.teardown()
    assert sorted(subject) == ["one", "two"]
    rows = [
        json.loads(line)
        for line in Path(runner.result_store.path).read_text().splitlines()
    ]
    assert sorted((r["task_id"], r["score_status"]) for r in rows) == [
        ("one", "valid_scored"),
        ("two", "valid_scored"),
    ]


def test_runner_rejects_duplicate_task_ids_before_dispatch(tmp_path, subject, monkeypatch):
    def tasks(_self, _config):
        return [BenchmarkTask("same", "Return two", "2"), BenchmarkTask("same", "Return one", "1")]

    monkeypatch.setattr(BenchmarkRegistry.get("committed_fixture"), "load_tasks", tasks)
    runner = Runner(configuration(tmp_path))
    try:
        runner.setup()
        with pytest.raises(ValueError, match="Duplicate benchmark task ID: 'same'"):
            runner.run()
    finally:
        runner.teardown()
    assert not subject
    assert not (tmp_path / "committed.jsonl").exists()
    assert not (tmp_path / "committed" / "run_manifest.json").exists()


def test_runner_refuses_linked_admission_directory_before_dispatch(tmp_path, subject):
    from alphadiana.results.attempts import UncertainAttemptError

    output = tmp_path / "results"
    separate = tmp_path / "fixture"
    separate.mkdir()
    run = output / "committed"
    run.mkdir(parents=True)
    (run / "attempt_admissions").symlink_to(separate, target_is_directory=True)

    runner = Runner(configuration(output))
    try:
        with pytest.raises(UncertainAttemptError, match="attempt history is unreadable or invalid"):
            runner.setup()
    finally:
        runner.teardown()

    assert not subject
    assert not list(separate.iterdir())
    assert not (run / "run_manifest.json").exists()
