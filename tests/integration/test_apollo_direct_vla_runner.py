"""Real Diana Runner admission of an Apollo Direct VLA batch with a late failure.

The batch protocol is Apollo's; its worker is a constructed in-process stand-in
that durably writes the same files and raises the same partial-batch error. No
simulator, GPU, or model service is used.
"""

import json
import sys

import pytest

import alphadiana as ad
from alphadiana.results.artifacts import Artifacts

RUN_ID = "apollo-batch-interrupted"


@pytest.fixture(scope="module")
def execution():
    """The real Apollo execution module owns the batch protocol contract."""
    return pytest.importorskip("alphaapollo.domains.robotics.execution")


@pytest.fixture
def interrupted_batch(execution, monkeypatch):
    """Finalize two episodes, then lose the third and fail the whole batch."""

    def execute_batch(_config, *, episodes, output_dir, **_kwargs):
        output_dir.mkdir(parents=True)
        (output_dir / "request.json").write_text(
            json.dumps({"episodes": list(episodes)}), encoding="utf-8"
        )
        (output_dir / "worker.log").write_text(
            "constructed worker log\n", encoding="utf-8"
        )
        results = {}
        for position, item in enumerate(episodes):
            task_id, meta = item["task_id"], item["episode"]
            identity = {
                key: meta.get(key)
                for key in ("benchmark", "suite", "task_name", "seed", "episode_index")
            }
            if position == 2:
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
            success = position == 0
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
        batch = {"api_version": 1, "completed": False, "episodes": results}
        (output_dir / "batch.json").write_text(
            json.dumps(batch, indent=2), encoding="utf-8"
        )
        raise execution.DirectVLABatchError(
            "Direct VLA batch failed: constructed third-episode interruption", batch
        )

    monkeypatch.setattr(execution, "execute_batch", execute_batch)


def test_interrupted_third_case_keeps_verified_outcomes_visible(
    interrupted_batch, tmp_path
):
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text("# constructed Apollo recipe\n", encoding="utf-8")
    artifacts = ad.runner(
        output_dir=str(tmp_path / "results"),
        run_id=RUN_ID,
        redo_all=True,
        task_retries=0,
    ).compute(
        data=ad.dataset(
            "liberopro",
            suites=["libero_10_task"],
            task_indices=[0],
            episodes=3,
            seed=7,
        ),
        agent=ad.agent(
            "direct_vla",
            version="0.1",
            apollo_config=str(recipe),
            python_executable=sys.executable,
            timeout=60,
        ),
        scorer=ad.scorer.create("native_episode"),
    )
    records = artifacts.records()
    assert len(records) == 3

    # Two finalized episodes keep their verified outcomes: a success and a
    # measured failure. The unfinished case stays an explicit runtime error.
    assert [record["score_status"] for record in records] == [
        "valid_scored",
        "valid_scored",
        "runtime_error",
    ]
    assert [record["correct"] for record in records] == [True, False, None]
    assert [record["score"] for record in records] == [1.0, 0.0, None]
    assert records[2]["response_json"]["completed"] is False
    assert records[2]["response_json"]["error"] == (
        "episode did not finalize before the batch ended"
    )
    assert "third-episode interruption" in records[2]["error"]["error"]
    for record in records:
        assert record["metadata"]["execution_mode"] == "direct_vla"
        assert record["metadata"]["batch_completed"] is False
        assert "third-episode interruption" in record["metadata"]["batch_error"]

    # The incomplete batch and its durable partial projection stay readable.
    durable = json.loads(
        artifacts.file(records[0], "apollo_batch.json").read_text(encoding="utf-8")
    )
    assert durable["completed"] is False
    assert [
        durable["episodes"][record["task_id"]]["completed"] for record in records
    ] == [True, True, False]
    evidence = artifacts.file(
        records[0], "apollo_" + records[0]["response_json"]["evidence_path"]
    )
    assert json.loads(evidence.read_text(encoding="utf-8")) == {
        "fixture": "constructed"
    }

    # Every record references one shared run-level batch directory that is not
    # any task's execution directory.
    batch_names = set()
    for record in records:
        apollo_refs = [
            reference
            for name, reference in record["artifact_manifest"]["files"].items()
            if name.startswith("apollo_")
        ]
        # The three batch files for every case, plus its own evidence when it
        # finalized.
        assert len(apollo_refs) == (
            4 if record["score_status"] == "valid_scored" else 3
        )
        for reference in apollo_refs:
            index = reference.find("direct_vla/")
            assert index >= 0, reference
            batch_names.add(reference[index:].split("/")[1])
    assert len(batch_names) == 1
    (batch_id,) = batch_names
    assert batch_id.startswith("batch-")
    execution_ids = [record["task_metadata"]["execution_id"] for record in records]
    assert all(
        execution_id and execution_id not in batch_id for execution_id in execution_ids
    )

    # Rescoring keeps the two outcomes and the unfinished case distinct.
    rescored = artifacts.rescore(ad.scorer.create("native_episode"))
    assert [record["score_status"] for record in rescored.records()] == [
        "valid_scored",
        "valid_scored",
        "runtime_error",
    ]

    persisted = Artifacts(tmp_path / "results" / f"{RUN_ID}.jsonl")
    assert [record["correct"] for record in persisted.records()] == [True, False, None]
