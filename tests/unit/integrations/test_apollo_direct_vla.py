"""Constructed Apollo batch readback contracts; no simulator or model service."""

import json
import sys
from pathlib import Path

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.direct_vla.agent import DirectVLAExecutionError
from alphadiana.harness.apollo.robotics.direct_vla import ApolloDirectVLA


@pytest.fixture(scope="module")
def execution():
    """The real Apollo execution module owns the batch protocol contract."""
    return pytest.importorskip("alphaapollo.domains.robotics.execution")


RECIPE = {"apollo_config": "", "python_executable": sys.executable, "timeout": 60}


def episode(index):
    return {
        "benchmark": "liberopro",
        "suite": "libero_10_task",
        "task_name": "synthetic_task",
        "seed": 7,
        "episode_index": index,
        "horizon": 10,
    }


def make_task(index, run):
    return BenchmarkTask(
        f"libero-synthetic-episode-{index:03d}",
        "statement",
        True,
        {
            "robotics": episode(index),
            "execution_id": f"{index:032d}",
            "_lifecycle_path": str(run / "lifecycle" / f"task-{index}.jsonl"),
        },
    )


def make_agent(run, *, tasks=3):
    agent = ApolloDirectVLA(dict(RECIPE, apollo_config=str(run / "recipe.yaml")))
    tasks = [make_task(index, run) for index in range(tasks)]
    agent.prepare(tasks, concurrency=1, cancelled=None)
    return agent, tasks


def project_batch(output_dir, episodes, outcomes):
    """Write the durable files a real batch worker leaves, then its projection.

    ``outcomes`` maps task ids to ``success``/``failure``; every other task is
    an episode that never finalized.
    """

    output_dir.mkdir(parents=True)
    (output_dir / "request.json").write_text(
        json.dumps({"episodes": list(episodes)}), encoding="utf-8"
    )
    (output_dir / "worker.log").write_text("constructed worker log\n", encoding="utf-8")
    results = {}
    for item in episodes:
        task_id, meta = item["task_id"], item["episode"]
        identity = {
            key: meta.get(key)
            for key in ("benchmark", "suite", "task_name", "seed", "episode_index")
        }
        outcome = outcomes.get(task_id)
        if outcome is None:
            results[task_id] = {
                "schema_version": 2,
                **identity,
                "completed": False,
                "success": None,
                "stop_reason": "error",
                "action_count": 0,
                "inference_count": 0,
                "wall_seconds": 0.0,
                "error": "episode did not finalize before the batch ended",
                "evidence_path": None,
            }
            continue
        success = outcome == "success"
        evidence = f"run/episodes/{task_id}/episode.json"
        path = output_dir / evidence
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"fixture": "constructed"}), encoding="utf-8")
        results[task_id] = {
            "schema_version": 2,
            **identity,
            "completed": True,
            "success": success,
            "stop_reason": "native_success" if success else "horizon",
            "action_count": 2 if success else meta["horizon"],
            "inference_count": 1,
            "wall_seconds": 0.5,
            "error": None,
            "evidence_path": evidence,
        }
    return results


def interrupted_batch(execution, monkeypatch, outcomes, *, error=None):
    """Make ``execute_batch`` fail after finalizing the given episodes."""

    def execute_batch(_config, *, episodes, output_dir, **_kwargs):
        results = project_batch(output_dir, episodes, outcomes)
        batch = {"api_version": 1, "completed": False, "episodes": results}
        (output_dir / "batch.json").write_text(
            json.dumps(batch, indent=2), encoding="utf-8"
        )
        if error is None:
            raise execution.DirectVLABatchError(
                "Direct VLA batch failed: constructed third-episode interruption",
                batch,
            )
        raise error

    monkeypatch.setattr(execution, "execute_batch", execute_batch)


def batch_directory_names(response):
    refs = response.artifact_manifest["files"]
    assert {"apollo_request.json", "apollo_batch.json", "apollo_worker.log"} <= set(
        refs
    )
    return {Path(ref).parts[1] for ref in refs.values()}


def test_late_batch_failure_keeps_verified_outcomes_and_run_identity(
    execution, tmp_path, monkeypatch
):
    run = tmp_path / "run"
    (run / "lifecycle").mkdir(parents=True)
    agent, tasks = make_agent(run)
    interrupted_batch(
        execution,
        monkeypatch,
        {
            tasks[0].task_id: "success",
            tasks[1].task_id: "failure",
        },
    )

    first, second = agent.solve(tasks[0]), agent.solve(tasks[1])
    assert (first.answer, first.finish_reason) == (True, "native_success")
    assert (second.answer, second.finish_reason) == (False, "horizon")
    for response in (first, second):
        # The incomplete batch stays visible on its retained outcomes too.
        assert response.metadata["batch_completed"] is False
        assert "third-episode interruption" in response.metadata["batch_error"]
        assert (
            "apollo_" + response.response_json["evidence_path"]
            in response.artifact_manifest["files"]
        )

    with pytest.raises(DirectVLAExecutionError) as unfinished:
        agent.solve(tasks[2])
    partial = unfinished.value.partial_response
    assert partial.answer is None
    assert partial.response_json["completed"] is False
    assert partial.response_json["error"] == (
        "episode did not finalize before the batch ended"
    )
    assert "third-episode interruption" in str(unfinished.value)
    assert partial.metadata["batch_completed"] is False

    # One run-level batch directory is shared by every record, and it is not
    # any task's execution directory.
    directories = batch_directory_names(first)
    directories |= batch_directory_names(second)
    directories |= batch_directory_names(partial)
    assert directories == {f"batch-{agent.batch_id}"}
    assert (
        agent.directory == run / "artifacts" / "direct_vla" / f"batch-{agent.batch_id}"
    )
    assert not any(
        task.metadata["execution_id"] in agent.directory.name for task in tasks
    )


def test_worker_crash_without_error_payload_reads_the_durable_batch(
    execution, tmp_path, monkeypatch
):
    run = tmp_path / "run"
    (run / "lifecycle").mkdir(parents=True)
    agent, tasks = make_agent(run)
    interrupted_batch(
        execution,
        monkeypatch,
        {tasks[1].task_id: "success"},
        error=RuntimeError("constructed readback fallback"),
    )

    with pytest.raises(DirectVLAExecutionError) as unfinalized:
        agent.solve(tasks[0])  # No entry in the partial batch: stayed unfinished.
    assert unfinalized.value.partial_response.response_json["error"] == (
        "episode did not finalize before the batch ended"
    )
    second = agent.solve(tasks[1])
    assert second.answer is True
    with pytest.raises(DirectVLAExecutionError) as unfinished:
        agent.solve(tasks[2])
    assert "RuntimeError: constructed readback fallback" in str(unfinished.value)
    assert unfinished.value.partial_response.response_json["error"] == (
        "episode did not finalize before the batch ended"
    )


def test_foreign_partial_projection_cannot_vouch_for_any_episode(
    execution, tmp_path, monkeypatch
):
    run = tmp_path / "run"
    (run / "lifecycle").mkdir(parents=True)
    agent, tasks = make_agent(run)

    def execute_batch(_config, *, episodes, output_dir, **_kwargs):
        results = project_batch(output_dir, episodes, {})
        results["diana-task-unknown"] = results[tasks[0].task_id]
        batch = {"api_version": 1, "completed": False, "episodes": results}
        (output_dir / "batch.json").write_text(json.dumps(batch), encoding="utf-8")
        raise execution.DirectVLABatchError("constructed foreign batch", batch)

    monkeypatch.setattr(execution, "execute_batch", execute_batch)
    for task in tasks:
        with pytest.raises(DirectVLAExecutionError) as failure:
            agent.solve(task)
        assert failure.value.partial_response.response_json["error"] == (
            "episode did not finalize before the batch ended"
        )
        assert failure.value.partial_response.metadata["batch_completed"] is False


def test_completed_batch_keeps_its_verified_replies(execution, tmp_path, monkeypatch):
    run = tmp_path / "run"
    (run / "lifecycle").mkdir(parents=True)
    agent, tasks = make_agent(run)

    def execute_batch(_config, *, episodes, output_dir, **_kwargs):
        results = project_batch(
            output_dir,
            episodes,
            {item["task_id"]: "failure" for item in episodes},
        )
        batch = {
            "api_version": 1,
            "completed": True,
            "end_to_end_seconds": 1.25,
            "episodes": results,
        }
        (output_dir / "batch.json").write_text(json.dumps(batch), encoding="utf-8")
        return batch

    monkeypatch.setattr(execution, "execute_batch", execute_batch)
    responses = [agent.solve(task) for task in tasks]
    assert [response.answer for response in responses] == [False] * 3
    assert responses[0].metadata["batch_completed"] is True
    assert responses[0].metadata["batch_end_to_end_seconds"] == 1.25
    assert "batch_error" not in responses[0].metadata


@pytest.mark.parametrize("guard", ["sandbox", "prepare", "lifecycle"])
def test_solve_guards_stay_explicit(execution, tmp_path, monkeypatch, guard):
    run = tmp_path / "run"
    (run / "lifecycle").mkdir(parents=True)
    if guard == "lifecycle":
        agent = ApolloDirectVLA(dict(RECIPE, apollo_config=str(run / "recipe.yaml")))
        task = make_task(0, run)
        task.metadata.pop("_lifecycle_path")
        agent.prepare([task], concurrency=1, cancelled=None)
        monkeypatch.setattr(
            execution,
            "execute_batch",
            lambda *a, **kw: pytest.fail("an unbound task started a batch"),
        )
        with pytest.raises(ValueError, match="Diana Runner"):
            agent.solve(task)
        return
    agent, tasks = make_agent(run)
    if guard == "sandbox":
        with pytest.raises(ValueError, match="without a sandbox"):
            agent.solve(tasks[0], sandbox=object())
    else:
        unprepared = ApolloDirectVLA(dict(RECIPE, apollo_config=str(run / "r.yaml")))
        with pytest.raises(ValueError, match="without a sandbox"):
            unprepared.solve(tasks[0])


@pytest.mark.parametrize(
    "profile,diagnostic",
    [("robodojo_fast10_v1", False), ("robodojo_fast5x50_officialloop_v1", True)],
)
def test_fast_records_name_their_decoding_profile(
    execution, tmp_path, monkeypatch, profile, diagnostic
):
    from alphadiana.data_preprocess.robotics.protocols import robodojo_fast10

    run = tmp_path / "run"
    (run / "lifecycle").mkdir(parents=True)
    agent, tasks = make_agent(run, tasks=1)
    # Only the protocol label is read here; the constructed episode stays LIBERO.
    tasks[0].metadata["robotics"]["protocol"] = robodojo_fast10.PROTOCOL

    def execute_batch(_config, *, episodes, output_dir, **_kwargs):
        results = project_batch(output_dir, episodes, {tasks[0].task_id: "failure"})
        for entry in results.values():
            entry["profile_id"] = profile
        return {"api_version": 1, "completed": True, "episodes": results}

    monkeypatch.setattr(execution, "execute_batch", execute_batch)
    response = agent.solve(tasks[0])
    assert response.metadata["apollo_profile_id"] == profile
    assert response.metadata.get("fast10_diagnostic_only", False) is diagnostic
