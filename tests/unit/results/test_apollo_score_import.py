"""Constructed content-locked Apollo capture with real producer admission."""

import json
from pathlib import Path

import pytest

from alphadiana.benchmarks.bio.score_artifact import canonical_digest
from alphadiana.data_preprocess.bio.state_readout_precheck import EvidenceFile
from alphadiana.integrations.apollo.bio_artifact import import_apollo_run
from alphadiana.workflows.bio_example import create_fixture
from tests.unit.data_preprocess.bio.test_state_readout_precheck import make_spec


def bound(value):
    return EvidenceFile.model_validate_json(json.dumps(value))


@pytest.fixture
def capture(tmp_path):
    from alphadiana.data_preprocess.bio import state_readout_precheck as provider

    fixture = create_fixture(tmp_path / "fixture")
    old = fixture["public"]
    raw = old.model_dump(mode="json")
    raw["train_ids"] = ["fit", "tune", "A", "B", "C", "D", *old.train_ids]
    public = type(old).model_validate_json(json.dumps(raw))
    fixture["public"] = public
    source = json.loads(Path(fixture["captured"]["path"]).read_text())
    method = source["method"]
    root = tmp_path / "apollo-run"
    root.mkdir()

    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, allow_nan=False, indent=2))

    spec = make_spec(
        root / "evidence",
        target_ids=public.target_ids,
        extra_train_ids=old.train_ids,
        binding_updates={
            "task_id": public.unit_id,
            "task_package_digest": public.task_package_digest,
            "split_digest": public.split_digest,
            "cell_context": public.cell_context,
            "checkpoint_sha256": method["checkpoint_sha256"],
            "model_spec_digest": method["model_spec_digest"],
            "readout_sha256": method["readout_sha256"],
            "control_sha256": method["control_digest"],
            "control_label": method["control_label"],
            "predicted_cells_per_candidate": 64,
            "control_cells": 64,
        },
    )
    admitted = provider.evaluate_precheck(spec, base=root / "evidence")
    assert admitted.disposition == "Ready", admitted.reasons
    admitted = provider.save_precheck_run(admitted, root / "producer")
    decision = admitted.model_dump(mode="json")
    record = {
        "path": "readout-prechecks/" + public.unit_id + ".json",
        "decision": decision,
    }
    write(root / record["path"], decision)
    preflight = {
        "status": "preflight_passed",
        "recipe": {
            "state": {"scout_cells_per_candidate": 64, "controls_per_call": 64},
            "dataset": {"repeat_seed": 42},
        },
        "units": [
            {
                "unit_id": public.unit_id,
                "readout_precheck": record,
                "files": {
                    "readout": method["readout_sha256"][7:],
                    "basal": method["control_digest"][7:],
                },
                "binding": {
                    "model_spec": {
                        "checkpoint_sha256": method["checkpoint_sha256"][7:]
                    },
                    "runtime_binding": {
                        "model_spec_digest": method["model_spec_digest"][7:]
                    },
                },
            }
        ],
    }
    write(root / "preflight.json", preflight)
    episodes = []
    for target in public.target_ids:
        episode = [public.unit_id, target, "agent_state", 42]
        directory = canonical_digest(episode)[7:]
        scores = {
            c: next(
                r["hit_score"]
                for r in source["scores"]
                if r["pert"] == c and r["pheno"] == target
            )
            for c in public.candidate_ids
        }
        receipt = {"status": "completed", "episode": episode}
        write(root / "episodes" / directory / "scores.json", scores)
        write(root / "episodes" / directory / "receipt.json", receipt)
        episodes.append(
            {
                "episode": episode,
                "directory": directory,
                "receipt_content": receipt,
                "scores_content": scores,
            }
        )
    lock = {
        "schema_version": 2,
        "content_version": 1,
        "capture_revision": "c" * 32,
        "status": "complete",
        "preflight_content": preflight,
        "readout_prechecks": {public.unit_id: record},
        "episodes": episodes,
    }
    write(root / "predictions.lock.json", lock)
    write(root / "predictions.reference.json", lock)
    return (
        fixture,
        root,
        bound(
            {
                "path": str(root / "predictions.lock.json"),
                "reference_path": str(root / "predictions.reference.json"),
            }
        ),
    )


def test_import_keeps_full_population_and_upstream_method_identity(capture):
    fixture, root, ref = capture
    scores = import_apollo_run(fixture["public"], ref, Path.cwd())
    scores.submission(fixture["public"])
    assert len(scores.scores) == 40
    assert scores.method.kind == "state" and scores.method.precheck_digest
    assert fixture["public"].unsupported_candidate_ids[0] in scores.candidate_ids


@pytest.mark.parametrize("damage", ["score", "receipt", "preflight", "snapshot"])
def test_changed_captured_bytes_are_rejected(capture, damage):
    fixture, root, ref = capture
    lock = json.loads((root / "predictions.lock.json").read_text())
    folder = root / "episodes" / lock["episodes"][0]["directory"]
    path = {
        "score": folder / "scores.json",
        "receipt": folder / "receipt.json",
        "preflight": root / "preflight.json",
        "snapshot": root / lock["readout_prechecks"][fixture["public"].unit_id]["path"],
    }[damage]
    raw = json.loads(path.read_text())
    if damage == "score":
        raw[next(iter(raw))] += 0.1
    elif damage == "snapshot":
        raw["macro_metric"] = 0.5
    else:
        raw["status"] = "changed"
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="content differs"):
        import_apollo_run(fixture["public"], ref, Path.cwd())


def test_partial_lock_is_not_a_completed_score_capture(capture):
    fixture, root, ref = capture
    lock = json.loads((root / "predictions.lock.json").read_text())
    lock["episodes"].pop()
    for path in (root / ref.path, root / ref.reference_path):
        path.write_text(json.dumps(lock))
    with pytest.raises(ValueError, match="every task target"):
        import_apollo_run(fixture["public"], ref, Path.cwd())
