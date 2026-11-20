"""Real Diana Runner admission of official RoboDojo exclusions.

The batch protocol is Apollo's; its worker is a constructed in-process
stand-in that finalizes one measured failure, one official support-arm
instability exclusion, and one unfinished episode in a failed batch. No
simulator, GPU, or model service is used.
"""

import json
import sys

import pytest

import alphadiana as ad
from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import REVISION

RUN_ID = "apollo-dojo-exclusion"


@pytest.fixture(scope="module")
def execution():
    """The real Apollo execution module owns the batch protocol contract."""
    return pytest.importorskip("alphaapollo.domains.robotics.execution")


@pytest.fixture
def unstable_batch(execution, monkeypatch):
    """Fail the batch after a measured failure and an official exclusion."""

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
            case = dict(meta["case"])
            outcome = {
                "layout_id": case["layout_id"],
                "reason": "terminal",
                "metric_authority": "vla-evaluation-harness",
                "harness_revision": REVISION,
                "native_step_limit": meta["horizon"],
            }
            entry = {
                "schema_version": 2,
                **identity,
                "protocol": meta["protocol"],
                "case": case,
                "actual_case": case,
                "action_count": 20,
                "inference_count": 3,
                "wall_seconds": 4.5,
            }
            if position == 0:  # A completed, measured task failure.
                evidence = f"run/episodes/{task_id}/episode.json"
                path = output_dir / evidence
                path.parent.mkdir(parents=True)
                path.write_text(
                    json.dumps({"fixture": "constructed"}), encoding="utf-8"
                )
                results[task_id] = {
                    **entry,
                    "completed": True,
                    "success": False,
                    "stop_reason": "native_terminal",
                    "error": None,
                    "evidence_path": evidence,
                    "native_outcome": {
                        **outcome,
                        "status": "native_completed",
                        "complete": True,
                        "valid_for_success_rate": True,
                        "native_success": False,
                        "native_control_steps": 20,
                        "score": 0.2,
                    },
                }
            elif position == 1:  # Official support-arm instability exclusion.
                results[task_id] = {
                    **entry,
                    "completed": False,
                    "success": None,
                    "stop_reason": "error",
                    "error": (
                        "Native episode is incomplete or invalid; excluded from "
                        "success rate"
                    ),
                    "evidence_path": None,
                    "native_outcome": {
                        **outcome,
                        "status": "native_unstable_excluded",
                        "native_unstable": True,
                        "complete": True,
                        "valid_for_success_rate": False,
                        "native_success": False,
                        "native_control_steps": 20,
                        "score": 0.2,
                    },
                }
            else:  # Interrupted before it finalized.
                results[task_id] = {
                    **entry,
                    "completed": False,
                    "success": None,
                    "stop_reason": "error",
                    "action_count": 0,
                    "inference_count": 0,
                    "wall_seconds": 0.0,
                    "error": "episode did not finalize before the batch ended",
                    "evidence_path": None,
                }
        batch = {"api_version": 1, "completed": False, "episodes": results}
        (output_dir / "batch.json").write_text(
            json.dumps(batch, indent=2), encoding="utf-8"
        )
        raise execution.DirectVLABatchError(
            "Direct VLA batch failed: constructed instability exclusion", batch
        )

    monkeypatch.setattr(execution, "execute_batch", execute_batch)


def test_official_exclusion_is_distinct_from_failure_and_runtime_error(
    unstable_batch, tmp_path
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
            "robodojo",
            panel="official",
            task_names=["align_blocks"],
            episodes=3,
            seed=0,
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

    failure, excluded, interrupted = records
    # The measured failure keeps its native score in the denominator.
    assert failure["score_status"] == "valid_scored"
    assert (failure["correct"], failure["score"]) == (False, 0.2)
    assert failure["finish_reason"] == "native_terminal"

    # The verified official exclusion is unscored and outside the denominator,
    # with its own finish reason and retained native evidence.
    assert excluded["score_status"] == "unscored"
    assert excluded["correct"] is None
    assert excluded["score"] is None
    assert excluded["finish_reason"] == "native_unstable_excluded"
    assert excluded["score_metadata"]["native_official_exclusion"] is True
    assert excluded["score_metadata"]["native_score"] == 0.2
    assert "exclusion" in excluded["rationale"]
    assert excluded["response_json"]["native_outcome"]["status"] == (
        "native_unstable_excluded"
    )

    # The unfinished episode is still a runtime error, not an exclusion.
    assert interrupted["score_status"] == "runtime_error"
    assert interrupted["correct"] is None
    assert interrupted["error"]["error"].endswith(
        "episode did not finalize before the batch ended"
    )

    # The incomplete batch stays visible beside its mixed outcomes.
    for record in records:
        assert record["metadata"]["batch_completed"] is False
        assert "instability exclusion" in record["metadata"]["batch_error"]

    # Rescoring keeps all three outcomes distinguishable; the runtime error
    # keeps its recorded error instead of gaining a score.
    rescored = artifacts.rescore(ad.scorer.create("native_episode"))
    assert [record["score_status"] for record in rescored.records()] == [
        "valid_scored",
        "unscored",
        "runtime_error",
    ]
    # The runtime error stays unscored (infrastructure-invalid), never score 0.
    assert [record["score"] for record in rescored.records()] == [0.2, None, None]
    assert [record["correct"] for record in rescored.records()] == [False, None, None]
    assert [record["finish_reason"] for record in rescored.records()] == [
        "native_terminal",
        "native_unstable_excluded",
        "error",
    ]
