"""Constructed Apollo lock-v2 capture, using its actual public file contract."""

import json
from pathlib import Path

import pytest

from alphadiana.bio.apollo_artifact import import_apollo_run
from alphadiana.bio.example import create_fixture, write_json
from alphadiana.bio.score_artifact import BoundFile, canonical_digest


def bound(value):
    return BoundFile.model_validate_json(json.dumps(value))


@pytest.fixture
def capture(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    p = fixture["public"]
    source = json.loads(Path(fixture["captured"]["path"]).read_text())
    method = source["method"]
    root = tmp_path / "apollo-run"
    root.mkdir()
    identity = {
        "task_id": p.unit_id,
        "task_package_digest": p.task_package_digest,
        "split_digest": p.split_digest,
        "cell_context": p.cell_context,
        "checkpoint_sha256": method["checkpoint_sha256"],
        "model_spec_digest": method["model_spec_digest"],
        "readout_sha256": method["readout_sha256"],
        "control_sha256": method["control_digest"],
        "control_label": method["control_label"],
        "predicted_cells_per_candidate": 64,
        "control_cells": 64,
        "feature_ids": ["constructed_feature"],
    }
    spec = {"schema_version": 1, "binding": identity}
    decision = {
        "schema_version": 1,
        "spec": spec,
        "spec_digest": canonical_digest(spec),
        "disposition": "Ready",
    }
    decision_ref = write_json(
        root / ("readout-prechecks/" + p.unit_id + ".json"), decision
    )
    record = {
        "path": "readout-prechecks/" + p.unit_id + ".json",
        "sha256": decision_ref["sha256"][7:],
        "decision_digest": canonical_digest(decision),
        "spec_digest": decision["spec_digest"],
    }
    preflight = {
        "status": "preflight_passed",
        "recipe": {
            "state": {"scout_cells_per_candidate": 64, "controls_per_call": 64},
            "dataset": {"repeat_seed": 42},
        },
        "units": [
            {
                "unit_id": p.unit_id,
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
    preflight_ref = write_json(root / "preflight.json", preflight)
    episodes = []
    for target in p.target_ids:
        episode = [p.unit_id, target, "agent_state", 42]
        directory = canonical_digest(episode)[7:]
        scores = {
            c: next(
                r["hit_score"]
                for r in source["scores"]
                if r["pert"] == c and r["pheno"] == target
            )
            for c in p.candidate_ids
        }
        score_ref = write_json(root / "episodes" / directory / "scores.json", scores)
        receipt_ref = write_json(
            root / "episodes" / directory / "receipt.json",
            {
                "status": "completed",
                "episode": episode,
                "scores_sha256": score_ref["sha256"][7:],
            },
        )
        episodes.append(
            {
                "episode": episode,
                "directory": directory,
                "receipt_sha256": receipt_ref["sha256"][7:],
            }
        )
    lock_ref = write_json(
        root / "predictions.lock.json",
        {
            "schema_version": 2,
            "status": "complete",
            "preflight_sha256": preflight_ref["sha256"][7:],
            "readout_prechecks": {p.unit_id: record},
            "episodes": episodes,
        },
    )
    return fixture, root, bound(lock_ref)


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
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest mismatch"):
        import_apollo_run(fixture["public"], ref, Path.cwd())


def test_partial_lock_is_not_a_completed_score_capture(capture):
    fixture, root, ref = capture
    lock = json.loads((root / "predictions.lock.json").read_text())
    lock["episodes"].pop()
    changed = bound(write_json(root / "predictions.lock.json", lock))
    with pytest.raises(ValueError, match="every task target"):
        import_apollo_run(fixture["public"], changed, Path.cwd())
