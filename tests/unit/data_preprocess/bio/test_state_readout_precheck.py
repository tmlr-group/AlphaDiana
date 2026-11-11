"""Constructed held-out fixtures; these establish contracts, not K562 readiness."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from alphadiana.data_preprocess.bio import state_readout_precheck as precheck

SHA = "sha256:" + "a" * 64


def make_spec(root, *, metric="macro_spearman"):
    binding = {
        "task_id": "constructed-task",
        "task_package_digest": SHA,
        "split_digest": SHA,
        "model_spec_digest": SHA,
        "checkpoint_sha256": SHA,
        "feature_ids": ["x", "y"],
        "cell_context": "constructed-cell",
        "control_label": "control",
        "predicted_cells_per_candidate": 2,
        "control_cells": 2,
        "control_sha256": SHA,
    }
    mapper = {
        "schema_version": 1,
        "unit_id": binding["task_id"],
        "task_package_digest": SHA,
        "split_digest": SHA,
        "model_spec_digest": SHA,
        "feature_ids": ["x", "y"],
        "train_candidate_ids": ["fit"],
        "refit": False,
        "mappings": {
            "first": {"coefficients": [1.0, 0.0], "intercept": 0.0},
            "second": {"coefficients": [0.0, 1.0], "intercept": 0.0},
        },
    }
    (root / "mapper.json").write_text(json.dumps(mapper))
    binding["readout_sha256"] = precheck.file_digest(root / "mapper.json")
    ids = ["A", "B", "C", "D"]
    means = np.asarray([[1, 2], [2, 1], [3, 4], [4, 3]], dtype=float)
    np.savez(
        root / "predictions.npz",
        candidate_ids=ids,
        feature_ids=["x", "y"],
        checkpoint_sha256=SHA,
        cell_context=binding["cell_context"],
        control_label="control",
        control_sha256=SHA,
        cells=np.repeat(means[:, None, :], 2, axis=1),
        controls=np.zeros((2, 2)),
    )
    np.savez(
        root / "targets.npz",
        candidate_ids=ids,
        target_ids=["first", "second"],
        task_package_digest=SHA,
        split_digest=SHA,
        values=means,
    )
    raw = {
        "binding": binding,
        "train_ids": ["fit", "tune", *ids],
        "fit_ids": ["fit"],
        "tune_ids": ["tune"],
        "validation_ids": ids,
        "target_ids": ["first", "second"],
        "target_meaning": "constructed signed response",
        "target_units": "arbitrary units",
        "score_direction": "larger_is_more_positive",
        "selection_locked_before_validation": True,
        "partition_seed": 42,
        "metric": metric,
        **{
            name: {"path": filename, "sha256": precheck.file_digest(root / filename)}
            for name, filename in (
                ("mapper", "mapper.json"),
                ("predictions", "predictions.npz"),
                ("targets", "targets.npz"),
            )
        },
    }
    lock = {
        "schema_version": 1,
        "fit_ids": raw["fit_ids"],
        "tune_ids": raw["tune_ids"],
        "validation_ids": ids,
        "partition_seed": 42,
        "mapper_sha256": raw["mapper"]["sha256"],
        "predictions_sha256": raw["predictions"]["sha256"],
        "selection_locked_before_validation": True,
    }
    (root / "selection.json").write_text(json.dumps(lock))
    raw["selection_lock"] = {
        "path": "selection.json",
        "sha256": precheck.file_digest(root / "selection.json"),
    }
    return precheck.StateReadoutPrecheckSpec.model_validate_json(json.dumps(raw))


def rewrite_npz(spec, root, name, **changes):
    ref = getattr(spec, name)
    with np.load(root / ref.path, allow_pickle=False) as data:
        arrays = {key: data[key] for key in data.files}
    arrays.update(changes)
    np.savez(root / ref.path, **arrays)
    spec = spec.model_copy(
        update={
            name: ref.model_copy(
                update={"sha256": precheck.file_digest(root / ref.path)}
            )
        }
    )
    if name == "predictions":
        lock_path = root / spec.selection_lock.path
        lock = json.loads(lock_path.read_text())
        lock["predictions_sha256"] = spec.predictions.sha256
        lock_path.write_text(json.dumps(lock))
        spec = spec.model_copy(
            update={
                "selection_lock": spec.selection_lock.model_copy(
                    update={"sha256": precheck.file_digest(lock_path)}
                )
            }
        )
    return spec


@pytest.mark.parametrize("metric", ["macro_spearman", "macro_pearson"])
def test_saved_decision_round_trip_and_read_only_loading(tmp_path, monkeypatch, metric):
    spec = make_spec(tmp_path, metric=metric)
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Ready"
    assert result.macro_metric == pytest.approx(1)
    assert result.maximum_absolute_error == 0
    out = tmp_path / "series" / "v1" / "run1"
    precheck.save_precheck_run(result, out)
    assert {p.name for p in out.iterdir()} == {
        "run.json",
        "config.json",
        "metrics.json",
        "decision.json",
    }
    with pytest.raises(FileExistsError):
        precheck.save_precheck_run(result, out)

    def forbidden(*args, **kwargs):
        raise AssertionError(
            "loading must not evaluate, fit, or parse prediction arrays"
        )

    from alphadiana.data_preprocess.bio import target_scoring

    monkeypatch.setattr(precheck, "_measure", forbidden)
    monkeypatch.setattr(target_scoring, "score_arrays", forbidden)
    monkeypatch.setattr(target_scoring, "fit_train_mapping", forbidden)
    monkeypatch.setattr(np, "load", forbidden)
    assert (
        precheck.load_precheck_decision(
            out / "decision.json",
            expected_sha256=precheck.file_digest(out / "decision.json"),
            expected_spec=spec,
            expected_binding=spec.binding,
            evidence_base=tmp_path,
        )
        == result
    )


@pytest.mark.parametrize("name", ["selection_lock", "mapper", "predictions", "targets"])
def test_missing_files_are_inconclusive(tmp_path, name):
    spec = make_spec(tmp_path)
    (tmp_path / getattr(spec, name).path).unlink()
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Inconclusive"
    assert name in result.reasons[0]


def test_absent_prediction_reference_and_changed_bytes(tmp_path):
    spec = make_spec(tmp_path)
    assert (
        precheck.evaluate_precheck(
            spec.model_copy(update={"predictions": None}), base=tmp_path
        ).disposition
        == "Inconclusive"
    )
    (tmp_path / spec.predictions.path).write_bytes(b"changed")
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


@pytest.mark.parametrize(
    "change",
    [
        {"fit_ids": ("A",)},
        {"tune_ids": ("A",)},
        {"validation_ids": ("A", "A")},
        {"train_ids": ("fit", "tune")},
        {"target_ids": ("first", "first")},
    ],
)
def test_split_isolation_and_duplicate_ids_fail(tmp_path, change):
    spec = make_spec(tmp_path).model_copy(update=change)
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_ids": ["D", "C", "B", "A"]},
        {"feature_ids": ["y", "x"]},
        {"control_label": "wrong"},
        {"checkpoint_sha256": "sha256:" + "b" * 64},
        {"cell_context": "wrong"},
        {"cells": np.ones((4, 1, 2))},
        {"controls": np.ones((1, 2))},
        {"cells": np.full((4, 2, 2), np.nan)},
    ],
)
def test_prediction_alignment_sampling_and_finiteness(tmp_path, changes):
    spec = rewrite_npz(make_spec(tmp_path), tmp_path, "predictions", **changes)
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_ids": ["fit", "B", "C", "D"]},
        {"target_ids": ["second", "first"]},
        {"values": np.ones((4, 2))},
        {"values": np.full((4, 2), np.inf)},
        {"split_digest": "wrong"},
        {"values": -np.asarray([[1, 2], [2, 1], [3, 4], [4, 3]])},
    ],
)
def test_invalid_or_nonpositive_held_out_scores(tmp_path, changes):
    spec = rewrite_npz(make_spec(tmp_path), tmp_path, "targets", **changes)
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


def test_independent_reconstruction_detects_mapper_drift(tmp_path, monkeypatch):
    from alphadiana.data_preprocess.bio import target_scoring

    spec = make_spec(tmp_path)
    original = target_scoring.score_arrays
    monkeypatch.setattr(target_scoring, "score_arrays", lambda *a: original(*a) + 0.01)
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Not ready"
    assert result.maximum_absolute_error > spec.parity_atol


@pytest.mark.parametrize(
    "field,value",
    [
        ("predicted_cells_per_candidate", 64),
        ("control_cells", 64),
        ("feature_ids", ("y", "x")),
        ("cell_context", "other"),
        ("checkpoint_sha256", "sha256:" + "b" * 64),
        ("readout_sha256", "sha256:" + "b" * 64),
    ],
)
def test_consumer_rejects_stale_binding(tmp_path, field, value):
    spec = make_spec(tmp_path)
    out = tmp_path / "run"
    precheck.save_precheck_run(precheck.evaluate_precheck(spec, base=tmp_path), out)
    with pytest.raises(ValueError, match="binding mismatch"):
        precheck.load_precheck_decision(
            out / "decision.json",
            expected_sha256=precheck.file_digest(out / "decision.json"),
            expected_spec=spec,
            expected_binding=spec.binding.model_copy(update={field: value}),
            evidence_base=tmp_path,
        )


def test_loader_rejects_tampered_decision_or_evidence(tmp_path):
    spec = make_spec(tmp_path)
    out = tmp_path / "run"
    precheck.save_precheck_run(precheck.evaluate_precheck(spec, base=tmp_path), out)
    path = out / "decision.json"
    digest = precheck.file_digest(path)
    (tmp_path / "targets.npz").unlink()
    with pytest.raises(FileNotFoundError):
        precheck.load_precheck_decision(
            path,
            expected_sha256=digest,
            expected_spec=spec,
            expected_binding=spec.binding,
            evidence_base=tmp_path,
        )
    path.write_text(path.read_text() + " ")
    with pytest.raises(ValueError, match="bytes changed"):
        precheck.load_precheck_decision(
            path,
            expected_sha256=digest,
            expected_spec=spec,
            expected_binding=spec.binding,
            evidence_base=tmp_path,
        )


def test_schema_and_ready_cannot_hide_missing_evidence(tmp_path):
    import jsonschema

    spec = make_spec(tmp_path)
    raw = precheck.evaluate_precheck(spec, base=tmp_path).model_dump(mode="json")
    jsonschema.validate(raw, precheck.StateReadoutPrecheckDecision.model_json_schema())
    raw["evidence_digests"].pop("predictions")
    with pytest.raises(ValueError, match="Ready requires"):
        precheck.StateReadoutPrecheckDecision.model_validate_json(json.dumps(raw))
    directory = Path(precheck.__file__).with_name("json")
    for name, model in precheck.SCHEMA_MODELS.items():
        assert (
            json.loads((directory / (name + ".json")).read_text())
            == model.model_json_schema()
        )


def test_decision_import_does_not_import_optional_science_or_apollo():
    code = """
import importlib.abc, sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'numpy', 'scipy', 'anndata', 'sklearn', 'alphaapollo'}:
            raise AssertionError(fullname)
sys.meta_path.insert(0, Guard())
from alphadiana.data_preprocess.bio.state_readout_precheck import load_precheck_decision
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_first_k562_binding_is_explicit_but_missing_evidence_is_not_ready(tmp_path):
    raw = make_spec(tmp_path).model_dump(mode="json")
    fit = [f"fit{i}" for i in range(686)]
    tune = [f"tune{i}" for i in range(229)]
    validation = [f"validation{i}" for i in range(229)]
    raw.update(
        profile="k562-state64-ridge100-v1",
        fit_ids=fit,
        tune_ids=tune,
        validation_ids=validation,
        train_ids=fit + tune + validation,
        target_ids=[f"constructed-hallmark{i}" for i in range(50)],
        target_meaning="signed Hallmark mean_diff",
        predictions=None,
    )
    raw["binding"].update(
        task_id="replogle_k562_essential_full-seed1",
        cell_context="k562",
        control_label="non-targeting",
        predicted_cells_per_candidate=64,
        control_cells=64,
        feature_ids=[f"constructed-feature{i}" for i in range(2000)],
        checkpoint_sha256="sha256:ca790099b46a87999bd030af24805cd48f8601b3d5eb17724ea4335dad3d7d60",
        readout_sha256="sha256:436126b66f4a119396d462a2e391f1a813fea0a19f6b86f0f8220635cacbff78",
    )
    raw["mapper"] = {
        "path": "missing-real-mapper.json",
        "sha256": raw["binding"]["readout_sha256"],
    }
    spec = precheck.StateReadoutPrecheckSpec.model_validate_json(json.dumps(raw))
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Inconclusive"
    altered = spec.model_copy(
        update={
            "binding": spec.binding.model_copy(
                update={"predicted_cells_per_candidate": 8}
            )
        }
    )
    decision = precheck.evaluate_precheck(altered, base=tmp_path)
    assert decision.disposition == "Not ready"
    assert "first-task binding" in decision.reasons[0]


def test_selection_lock_is_checked(tmp_path):
    spec = make_spec(tmp_path)
    path = tmp_path / spec.selection_lock.path
    raw = json.loads(path.read_text())
    raw["validation_ids"] = ["fit"]
    path.write_text(json.dumps(raw))
    spec = spec.model_copy(
        update={
            "selection_lock": spec.selection_lock.model_copy(
                update={"sha256": precheck.file_digest(path)}
            )
        }
    )
    decision = precheck.evaluate_precheck(spec, base=tmp_path)
    assert decision.disposition == "Not ready"
    assert "selection lock" in decision.reasons[0]


def test_missing_scientific_dependency_is_inconclusive(tmp_path, monkeypatch):
    spec = make_spec(tmp_path)

    def unavailable(*args):
        raise ImportError("constructed missing scipy")

    monkeypatch.setattr(precheck, "_measure", unavailable)
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Inconclusive"
    assert "alphadiana[bio]" in result.reasons[0]


@pytest.mark.parametrize("name", ["mapper", "selection_lock"])
@pytest.mark.parametrize("value", [[], None, 1, "invalid"])
def test_malformed_json_roots_produce_retained_not_ready_decisions(
    tmp_path, name, value
):
    spec = make_spec(tmp_path)
    ref = getattr(spec, name)
    path = tmp_path / ref.path
    path.write_text(json.dumps(value))
    ref = ref.model_copy(update={"sha256": precheck.file_digest(path)})
    spec = spec.model_copy(update={name: ref})
    if name == "mapper":
        spec = spec.model_copy(
            update={
                "binding": spec.binding.model_copy(
                    update={"readout_sha256": ref.sha256}
                )
            }
        )
        lock_path = tmp_path / spec.selection_lock.path
        lock = json.loads(lock_path.read_text())
        lock["mapper_sha256"] = ref.sha256
        lock_path.write_text(json.dumps(lock))
        spec = spec.model_copy(
            update={
                "selection_lock": spec.selection_lock.model_copy(
                    update={"sha256": precheck.file_digest(lock_path)}
                )
            }
        )
    decision = precheck.evaluate_precheck(spec, base=tmp_path)
    assert decision.disposition == "Not ready"
    assert "JSON object" in decision.reasons[0]
    out = tmp_path / "malformed-evidence-run"
    precheck.save_precheck_run(decision, out)
    assert json.loads((out / "decision.json").read_text())["disposition"] == "Not ready"


def test_malformed_archive_is_not_ready(tmp_path):
    spec = make_spec(tmp_path)
    path = tmp_path / "predictions.npz"
    path.write_bytes(b"not a valid array archive")
    spec = spec.model_copy(
        update={
            "predictions": spec.predictions.model_copy(
                update={"sha256": precheck.file_digest(path)}
            )
        }
    )
    lock_path = tmp_path / spec.selection_lock.path
    raw = json.loads(lock_path.read_text())
    raw["predictions_sha256"] = spec.predictions.sha256
    lock_path.write_text(json.dumps(raw))
    spec = spec.model_copy(
        update={
            "selection_lock": spec.selection_lock.model_copy(
                update={"sha256": precheck.file_digest(lock_path)}
            )
        }
    )
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


@pytest.mark.parametrize("missing", [False, True])
def test_real_cli_records_success_and_missing_evidence(tmp_path, missing):
    spec = make_spec(tmp_path)
    (tmp_path / "spec.json").write_text(spec.model_dump_json())
    if missing:
        (tmp_path / "targets.npz").unlink()
    out = tmp_path / "cli-run"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            precheck.__name__,
            "--spec",
            str(tmp_path / "spec.json"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == (2 if missing else 0), result.stderr
    assert json.loads((out / "decision.json").read_text())["disposition"] == (
        "Inconclusive" if missing else "Ready"
    )


def test_cli_retains_invalid_specification(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"unknown": true}')
    out = tmp_path / "bad-run"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            precheck.__name__,
            "--spec",
            str(path),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert (
        json.loads((out / "run.json").read_text())["status"] == "invalid_specification"
    )
    assert not (out / "decision.json").exists()
