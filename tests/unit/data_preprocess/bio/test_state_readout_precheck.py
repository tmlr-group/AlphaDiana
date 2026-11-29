"""Constructed held-out fixtures; these establish contracts, not K562 readiness."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from alphadiana.data_preprocess.bio import state_readout_precheck as precheck

SHA = "sha256:" + "a" * 64


def make_spec(
    root,
    *,
    metric="macro_spearman",
    binding_updates=None,
    target_ids=("first", "second"),
    extra_train_ids=(),
):
    (root / "approved").mkdir(parents=True, exist_ok=True)
    binding = {
        "task_id": "constructed-task",
        "task_package_digest": SHA,
        "split_digest": SHA,
        "model_spec_digest": SHA,
        "checkpoint_sha256": SHA,
        "readout_sha256": SHA,
        "feature_ids": ["x", "y"],
        "cell_context": "constructed-cell",
        "control_label": "control",
        "predicted_cells_per_candidate": 2,
        "control_cells": 2,
        "control_sha256": SHA,
    }
    binding.update(binding_updates or {})
    mapper = {
        "schema_version": 1,
        "unit_id": binding["task_id"],
        "task_package_digest": binding["task_package_digest"],
        "split_digest": binding["split_digest"],
        "model_spec_digest": binding["model_spec_digest"],
        "feature_ids": ["x", "y"],
        "train_candidate_ids": ["fit"],
        "refit": False,
        "mappings": {
            target_ids[0]: {"coefficients": [1.0, 0.0], "intercept": 0.0},
            target_ids[1]: {"coefficients": [0.0, 1.0], "intercept": 0.0},
        },
    }
    ids = ["A", "B", "C", "D"]
    means = np.asarray([[1, 2], [2, 1], [3, 4], [4, 3]], dtype=float)
    predictions = {
        "candidate_ids": ids,
        "feature_ids": ["x", "y"],
        "checkpoint_sha256": binding["checkpoint_sha256"],
        "cell_context": binding["cell_context"],
        "control_label": binding["control_label"],
        "control_sha256": binding["control_sha256"],
        "cells": np.repeat(
            means[:, None, :], binding["predicted_cells_per_candidate"], axis=1
        ),
        "controls": np.zeros((binding["control_cells"], 2)),
    }
    targets = {
        "candidate_ids": ids,
        "target_ids": list(target_ids),
        "task_package_digest": binding["task_package_digest"],
        "split_digest": binding["split_digest"],
        "values": means,
    }
    for directory in (root, root / "approved"):
        (directory / "mapper.json").write_text(json.dumps(mapper))
        np.savez(directory / "predictions.npz", **predictions)
        np.savez(directory / "targets.npz", **targets)
    raw = {
        "binding": binding,
        "train_ids": ["fit", "tune", *ids, *extra_train_ids],
        "fit_ids": ["fit"],
        "tune_ids": ["tune"],
        "validation_ids": ids,
        "target_ids": list(target_ids),
        "target_meaning": "constructed signed response",
        "target_units": "arbitrary units",
        "score_direction": "larger_is_more_positive",
        "selection_locked_before_validation": True,
        "partition_seed": 42,
        "metric": metric,
        **{
            name: {
                "path": filename,
                "reference_path": "approved/" + filename,
                "format": "npz" if filename.endswith(".npz") else "json",
            }
            for name, filename in (
                ("mapper", "mapper.json"),
                ("predictions", "predictions.npz"),
                ("targets", "targets.npz"),
                ("selection_lock", "selection.json"),
            )
        },
    }
    lock = {
        "schema_version": 2,
        "fit_ids": raw["fit_ids"],
        "tune_ids": raw["tune_ids"],
        "validation_ids": ids,
        "partition_seed": 42,
        "mapper": mapper,
        "predictions_reference": raw["predictions"]["reference_path"],
        "selection_locked_before_validation": True,
    }
    for directory in (root, root / "approved"):
        (directory / "selection.json").write_text(json.dumps(lock))
    return precheck.StateReadoutPrecheckSpec.model_validate_json(json.dumps(raw))


def rewrite_npz(spec, root, name, **changes):
    # Approve the deliberately changed fixture too: domain checks must still reject
    # bad membership, sampling and numeric values after content comparison passes.
    ref = getattr(spec, name)
    with np.load(root / ref.path, allow_pickle=False) as data:
        arrays = {key: data[key] for key in data.files}
    arrays.update(changes)
    for path in (ref.path, ref.reference_path):
        np.savez(root / path, **arrays)
    return spec


@pytest.mark.parametrize("metric", ["macro_spearman", "macro_pearson"])
def test_saved_decision_round_trip_and_read_only_loading(tmp_path, monkeypatch, metric):
    spec = make_spec(tmp_path, metric=metric)
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Ready"
    assert result.macro_metric == pytest.approx(1)
    assert result.maximum_absolute_error == 0
    out = tmp_path / "series" / "v1" / "run1"
    result = precheck.save_precheck_run(result, out)
    assert {p.name for p in out.iterdir()} == {
        "run.json",
        "config.json",
        "metrics.json",
        "decision.json",
        "decision.reference.json",
        "evidence",
    }
    with pytest.raises(FileExistsError):
        precheck.save_precheck_run(result, out)

    def forbidden(*args, **kwargs):
        raise AssertionError("loading must not evaluate or fit")

    from alphadiana.data_preprocess.bio import target_scoring

    monkeypatch.setattr(precheck, "_measure", forbidden)
    monkeypatch.setattr(target_scoring, "score_arrays", forbidden)
    monkeypatch.setattr(target_scoring, "fit_train_mapping", forbidden)
    assert (
        precheck.load_precheck_decision(
            out / "decision.json",
            expected_decision=json.loads(
                (out / "decision.reference.json").read_bytes()
            ),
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
            expected_decision=json.loads(
                (out / "decision.reference.json").read_bytes()
            ),
            expected_spec=spec,
            expected_binding=spec.binding.model_copy(update={field: value}),
            evidence_base=tmp_path,
        )


def test_loader_rejects_tampered_decision_or_evidence(tmp_path):
    spec = make_spec(tmp_path)
    out = tmp_path / "run"
    precheck.save_precheck_run(precheck.evaluate_precheck(spec, base=tmp_path), out)
    path = out / "decision.json"

    def load():
        return precheck.load_precheck_decision(
            path,
            expected_decision=json.loads(
                (out / "decision.reference.json").read_bytes()
            ),
            expected_spec=spec,
            expected_binding=spec.binding,
            evidence_base=tmp_path,
        )

    original = path.read_bytes()
    path.write_bytes(original + b" ")
    assert load().disposition == "Ready"  # JSON formatting is not data drift.
    raw = json.loads(original)
    raw["macro_metric"] = 0.5
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="JSON content differs"):
        load()
    path.write_bytes(original)
    with np.load(tmp_path / "targets.npz", allow_pickle=False) as data:
        arrays = {key: data[key] for key in data.files}
    arrays["values"] = arrays["values"].copy()
    arrays["values"][0, 0] += 0.1
    np.savez(tmp_path / "targets.npz", **arrays)
    with pytest.raises(ValueError, match="array evidence"):
        load()
    (tmp_path / "targets.npz").unlink()
    with pytest.raises(FileNotFoundError):
        load()


def test_repacking_npz_preserves_values_but_changed_predictions_are_rejected(tmp_path):
    spec = make_spec(tmp_path)
    path = tmp_path / spec.predictions.path
    with np.load(path, allow_pickle=False) as data:
        arrays = {key: data[key] for key in reversed(data.files)}
    np.savez_compressed(path, **arrays)
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Ready"
    arrays["cells"] = arrays["cells"].copy()
    arrays["cells"][0, 0, 0] += 0.01
    np.savez_compressed(path, **arrays)
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


@pytest.mark.parametrize("change_before_save", [False, True])
def test_ready_archive_is_the_evaluated_data_not_later_approved_inputs(
    tmp_path, monkeypatch, change_before_save
):
    spec = make_spec(tmp_path)
    evaluated = precheck.evaluate_precheck(spec, base=tmp_path)
    out = tmp_path / "published"
    if not change_before_save:
        saved = precheck.save_precheck_run(evaluated, out)
    # Both mutable source copies now agree, so reference equality alone would
    # accept these constant predictions under the old Ready metric.
    rewrite_npz(spec, tmp_path, "predictions", cells=np.ones((4, 2, 2)))
    if change_before_save:
        saved = precheck.save_precheck_run(evaluated, out)
    monkeypatch.setattr(
        precheck, "_measure", lambda *a: pytest.fail("consumer recomputed metric")
    )
    with pytest.raises(ValueError, match="evaluated evidence changed: predictions"):
        precheck.load_precheck_decision(
            out / "decision.json",
            expected_decision=saved.model_dump(mode="json"),
            expected_spec=spec,
            expected_binding=spec.binding,
            evidence_base=tmp_path,
        )


def test_evaluated_ready_is_not_admissible_before_publication(tmp_path):
    spec = make_spec(tmp_path)
    evaluated = precheck.evaluate_precheck(spec, base=tmp_path)
    path = tmp_path / "not-published.json"
    path.write_text(evaluated.model_dump_json())
    with pytest.raises(ValueError, match="published"):
        precheck.load_precheck_decision(
            path,
            expected_decision=evaluated.model_dump(mode="json"),
            expected_spec=spec,
            expected_binding=spec.binding,
            evidence_base=tmp_path,
        )


def test_selection_lock_binds_actual_mapper_values(tmp_path):
    spec = make_spec(tmp_path)
    lock = json.loads((tmp_path / spec.selection_lock.path).read_bytes())
    lock["mapper"]["mappings"]["first"]["coefficients"][0] = 1.01
    for path in (spec.selection_lock.path, spec.selection_lock.reference_path):
        (tmp_path / path).write_text(json.dumps(lock))
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Not ready"
    assert "selection lock" in result.reasons[0]


def test_hash_only_reference_and_legacy_decision_are_not_silently_admitted(tmp_path):
    with pytest.raises(ValueError, match="reference_path"):
        precheck.EvidenceFile.model_validate({"path": "x.json", "sha256": SHA})
    spec = make_spec(tmp_path)
    raw = precheck.evaluate_precheck(spec, base=tmp_path).model_dump(mode="json")
    raw["schema_version"] = 1
    with pytest.raises(ValueError, match="schema_version"):
        precheck.StateReadoutPrecheckDecision.model_validate_json(json.dumps(raw))


def test_evidence_cannot_use_itself_as_approval(tmp_path):
    spec = make_spec(tmp_path)
    spec = spec.model_copy(
        update={
            "mapper": spec.mapper.model_copy(
                update={"reference_path": spec.mapper.path}
            )
        }
    )
    assert precheck.evaluate_precheck(spec, base=tmp_path).disposition == "Not ready"


def test_array_header_is_checked_before_numpy_allocates(tmp_path, monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile

    spec = make_spec(tmp_path)
    header = BytesIO()
    np.lib.format.write_array_header_1_0(
        header, {"descr": "<f8", "fortran_order": False, "shape": (2**40,)}
    )
    for path in (spec.predictions.path, spec.predictions.reference_path):
        with ZipFile(tmp_path / path, "w") as archive:
            archive.writestr("cells.npy", header.getvalue())
    monkeypatch.setattr(
        np,
        "load",
        lambda *a, **k: pytest.fail("malformed header reached array allocation"),
    )
    result = precheck.evaluate_precheck(spec, base=tmp_path)
    assert result.disposition == "Not ready"
    assert "header" in result.reasons[0]


def test_registered_reference_resolves_its_own_evidence_directory(tmp_path):
    candidate_root, registered_root = tmp_path / "candidate", tmp_path / "registered"
    candidate = make_spec(candidate_root)
    registered = make_spec(registered_root).model_copy(
        update={"profile": "k562-state64-ridge100-v1"}
    )
    approval = registered_root / "profile.json"
    approval.write_text(registered.model_dump_json())
    candidate = candidate.model_copy(
        update={"profile": registered.profile, "profile_reference": str(approval)}
    )
    payloads = {
        name: getattr(candidate, name).read(candidate_root)
        for name in ("selection_lock", "mapper", "predictions", "targets")
    }
    # This exercises reference resolution only; the tiny fixture cannot satisfy
    # the registered profile's 2,000-feature/686-fit scientific admission rule.
    precheck._check_profile_reference(candidate, candidate_root, payloads)
    candidate = rewrite_npz(
        candidate, candidate_root, "predictions", cells=np.ones((4, 2, 2))
    )
    payloads["predictions"] = candidate.predictions.read(candidate_root)
    with pytest.raises(ValueError, match="array evidence"):
        precheck._check_profile_reference(candidate, candidate_root, payloads)


def test_registered_approval_cannot_be_the_candidate_specification(tmp_path):
    candidate = make_spec(tmp_path).model_copy(
        update={
            "profile": "k562-state64-ridge100-v1",
            "profile_reference": "candidate.json",
        }
    )
    (tmp_path / "candidate.json").write_text(candidate.model_dump_json())
    with pytest.raises(ValueError, match="standalone"):
        precheck._check_profile_reference(candidate, tmp_path)


def test_scientific_names_in_ready_payload_survive_persistence(tmp_path):
    from alphadiana.benchmarks.bio.score_artifact import BioMethod
    from alphadiana.results.store import _redact_for_persistence

    target = "HALLMARK_PROTEIN_SECRETION"
    spec = make_spec(tmp_path, target_ids=(target, "second"))
    decision = precheck.save_precheck_run(
        precheck.evaluate_precheck(spec, base=tmp_path), tmp_path / "published"
    )
    method = BioMethod(
        kind="state",
        name="fixture",
        source_revision="fixture-v2",
        checkpoint_sha256=SHA,
        model_spec_digest=SHA,
        readout_sha256=SHA,
        feature_axis_digest=SHA,
        control_digest=SHA,
        control_label="control",
        predicted_cells_per_candidate=2,
        control_cells=2,
        feature_ids=("x", "y"),
        precheck_decision_json=decision.model_dump_json(),
    )
    saved = _redact_for_persistence(method.model_dump(mode="json"))
    restored = BioMethod.model_validate_json(json.dumps(saved))
    assert json.loads(restored.precheck_decision_json)["correlations"][target] == 1.0


def test_schema_and_ready_cannot_hide_missing_evidence(tmp_path):
    import jsonschema

    spec = make_spec(tmp_path)
    raw = precheck.evaluate_precheck(spec, base=tmp_path).model_dump(mode="json")
    jsonschema.validate(raw, precheck.StateReadoutPrecheckDecision.model_json_schema())
    raw["evidence_files"].pop("predictions")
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
        profile_reference="approved-profile.json",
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
        "reference_path": "approved/missing-real-mapper.json",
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
    raw = json.loads((tmp_path / spec.selection_lock.path).read_text())
    raw["validation_ids"] = ["fit"]
    for path in (spec.selection_lock.path, spec.selection_lock.reference_path):
        (tmp_path / path).write_text(json.dumps(raw))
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
    for path in (ref.path, ref.reference_path):
        (tmp_path / path).write_text(json.dumps(value))
    decision = precheck.evaluate_precheck(spec, base=tmp_path)
    assert decision.disposition == "Not ready"
    assert "JSON object" in decision.reasons[0]
    out = tmp_path / "malformed-evidence-run"
    precheck.save_precheck_run(decision, out)
    assert json.loads((out / "decision.json").read_text())["disposition"] == "Not ready"


def test_malformed_archive_is_not_ready(tmp_path):
    spec = make_spec(tmp_path)
    for path in (spec.predictions.path, spec.predictions.reference_path):
        (tmp_path / path).write_bytes(b"not a valid array archive")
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
        check=False,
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
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert (
        json.loads((out / "run.json").read_text())["status"] == "invalid_specification"
    )
    assert not (out / "decision.json").exists()


@pytest.mark.parametrize("kind", ["duplicate", "precision", "boolean"])
def test_registered_approval_preserves_raw_scientific_json(tmp_path, kind):
    registered = make_spec(tmp_path).model_copy(
        update={"profile": "k562-state64-ridge100-v1"}
    )
    text = registered.model_dump_json()
    if kind == "duplicate":
        text = text.replace('"parity_atol":', '"parity_atol":0.1,"parity_atol":')
    elif kind == "precision":
        text = text.replace(
            '"parity_atol":1e-6', '"parity_atol":0.00000100000000000000001'
        )
    else:
        text = text.replace(
            '"selection_locked_before_validation":true',
            '"selection_locked_before_validation":1',
        )
    approval = tmp_path / "profile.json"
    approval.write_text(text)
    candidate = registered.model_copy(update={"profile_reference": str(approval)})
    with pytest.raises(ValueError):
        precheck._check_profile_reference(candidate, tmp_path)


def test_npz_aliases_cannot_hide_a_changed_array():
    from io import BytesIO

    from alphadiana.benchmarks.bio.content import compare_contents

    before, after = BytesIO(), BytesIO()
    np.savez(before, **{"a": [1.0], "a.npy": [2.0]})
    np.savez(after, **{"a": [1.0], "a.npy": [3.0]})
    with pytest.raises(ValueError, match="member"):
        compare_contents(after.getvalue(), before.getvalue(), kind="npz")


def test_npz_directory_budget_precedes_zipfile_allocation(monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile

    from alphadiana.benchmarks.bio import content

    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        for index in range(65):
            archive.writestr(str(index) + ".npy", b"")
    monkeypatch.setattr(
        content, "ZipFile", lambda *a: pytest.fail("allocated oversized directory")
    )
    with pytest.raises(ValueError, match="directory exceeds"):
        content.compare_contents(raw.getvalue(), raw.getvalue(), kind="npz")


@pytest.mark.parametrize("version,width", [((1, 0), 2), ((2, 0), 4)])
def test_npy_header_body_is_bounded_before_numpy_reads_it(version, width):
    from io import BytesIO

    from alphadiana.benchmarks.bio.content import _check_npy_header

    class BoundedHeader(BytesIO):
        def read(self, size=-1):
            assert 0 <= size <= 8, "oversized header body was requested"
            return super().read(size)

    stream = BoundedHeader(
        np.lib.format.magic(*version) + (10001).to_bytes(width, "little") + b"x" * 10001
    )
    with pytest.raises(ValueError, match="header exceeds"):
        _check_npy_header(stream, len(stream.getvalue()), np)


def test_npz_comparison_accepts_equivalent_fortran_and_endian_storage():
    from io import BytesIO

    from alphadiana.benchmarks.bio.content import compare_contents

    left, right = BytesIO(), BytesIO()
    values = np.arange(70000, dtype=float).reshape(1000, 70)
    np.savez_compressed(left, values=values)
    np.savez(right, values=np.asarray(values, dtype=">f8", order="F"))
    compare_contents(left.getvalue(), right.getvalue(), kind="npz")


def test_candidate_spec_precision_is_checked_before_profile_comparison(tmp_path):
    raw = (
        make_spec(tmp_path)
        .model_dump_json()
        .replace('"parity_atol":1e-6', '"parity_atol":0.00000100000000000000001')
    )
    with pytest.raises(ValueError, match="numeric precision"):
        precheck.StateReadoutPrecheckSpec.model_validate_json(raw)


@pytest.mark.parametrize("codec", [12, 14])
def test_npz_rejects_unbounded_codecs_before_opening_a_member(monkeypatch, codec):
    from io import BytesIO
    from zipfile import ZipFile

    from alphadiana.benchmarks.bio import content

    member, payload = BytesIO(), BytesIO()
    np.save(member, np.asarray([1.0]))
    with ZipFile(payload, "w", compression=codec) as archive:
        archive.writestr("values.npy", member.getvalue())
    monkeypatch.setattr(
        ZipFile, "open", lambda *a, **k: pytest.fail("opened unsupported codec")
    )
    with pytest.raises(ValueError, match="array evidence"):
        content.compare_contents(payload.getvalue(), payload.getvalue(), kind="npz")


def test_npz_rejects_a_zip64_locator_inside_classic_directory_comment():
    import struct
    from io import BytesIO
    from zipfile import ZipFile, ZipInfo

    from alphadiana.benchmarks.bio.content import _check_zip_directory

    payload = BytesIO()
    info = ZipInfo("values.npy")
    info.comment = struct.pack("<4sLQL", b"PK\x06\x07", 0, 0, 1)
    with ZipFile(payload, "w") as archive:
        archive.writestr(info, b"")
    with pytest.raises(ValueError, match="ZIP64 directory"):
        _check_zip_directory(BytesIO(payload.getvalue()))
