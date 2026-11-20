"""Unit and contract tests for the CellOracle PerturbHD baseline and direct Bio method."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
from alphadiana.bio.celloracle_artifact import (
    celloracle_scores,
    fit_celloracle_grn,
    fit_celloracle_readout,
    simulate_celloracle_shifts,
)
from alphadiana.bio.example import create_fixture, write_json
from alphadiana.bio.score_artifact import (
    BoundFile,
    CandidateScores,
    CellOracleMethod,
    canonical_digest,
    train_mean_scores,
)
from alphadiana.harness.direct_bio.agent import DirectBioAgent


def bound(value: dict) -> BoundFile:
    return BoundFile.model_validate_json(json.dumps(value))


def test_grn_ridge_and_multistep_propagation_match_closed_form():
    features = ("TF1", "TF2", "TARGET")
    cells = np.asarray(
        [
            [2.0, 4.0, 8.0],
            [4.0, 8.0, 16.0],
            [6.0, 12.0, 24.0],
            [8.0, 16.0, 32.0],
        ],
        dtype=float,
    )
    grn = {"TF2": ("TF1",), "TARGET": ("TF2",)}
    coef, active = fit_celloracle_grn(cells, features, grn, ridge_alpha=1.0)
    assert active == frozenset({"TF1", "TF2"})
    assert np.all(np.diag(coef) == 0.0)
    # Centered x_TF1 = [-3, -1, 1, 3], sum(x^2) = 20; y_TF2 = 2 * x_TF1 -> b12 = 40 / 21
    expected_b12 = 40.0 / 21.0
    # Centered x_TF2 = [-6, -2, 2, 6], sum(x^2) = 80; y_TARGET = 2 * x_TF2 -> b23 = 160 / 81
    expected_b23 = 160.0 / 81.0
    np.testing.assert_allclose(coef[0, 1], expected_b12, rtol=0, atol=1e-12)
    np.testing.assert_allclose(coef[1, 2], expected_b23, rtol=0, atol=1e-12)
    assert coef[0, 2] == 0.0

    mean = cells.mean(axis=0)  # [5.0, 10.0, 20.0]
    shifts_1 = simulate_celloracle_shifts(
        mean,
        coef,
        features,
        ("TF1", "TARGET"),
        unsupported_ids=("TARGET",),
        propagation_steps=1,
    )
    # Step 1 from TF1 knockout (delta_TF1 = -5.0): TF2 shift = -5.0 * b12, TARGET shift = 0.0
    np.testing.assert_allclose(
        shifts_1[0], [-5.0, -5.0 * expected_b12, 0.0], rtol=0, atol=1e-12
    )
    np.testing.assert_allclose(shifts_1[1], [0.0, 0.0, 0.0], rtol=0, atol=1e-12)

    shifts_2 = simulate_celloracle_shifts(
        mean,
        coef,
        features,
        ("TF1",),
        propagation_steps=2,
    )
    # Step 2 propagates TF2 shift to TARGET while clamping TF1 at -5.0
    np.testing.assert_allclose(
        shifts_2[0],
        [-5.0, -5.0 * expected_b12, -5.0 * expected_b12 * expected_b23],
        rtol=0,
        atol=1e-12,
    )


def test_self_edges_and_inactive_grn_are_rejected():
    cells = np.asarray([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], dtype=float)
    with pytest.raises(ValueError, match="non-self"):
        fit_celloracle_grn(cells, ("A", "B"), {"A": ("A",)}, ridge_alpha=1.0)
    with pytest.raises(ValueError, match="no active edges"):
        fit_celloracle_grn(cells, ("A", "B"), {"OUTSIDE": ("A",)}, ridge_alpha=1.0)


def test_train_only_readout_fitting_maps_unsupported_candidates_to_train_mean(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    public = fixture["public"]
    co_root = fixture["root"] / "celloracle"
    spec = json.loads((co_root / "spec.json").read_text())
    grn = json.loads((co_root / "base_grn.json").read_text())
    control = json.loads((co_root / "control.json").read_text())

    readout = fit_celloracle_readout(
        public,
        feature_ids=spec["feature_ids"],
        control_cells=control["cells"],
        regulators_by_target=grn["regulators_by_target"],
        ridge_alpha=10.0,
        propagation_steps=3,
        readout_alpha=1.0,
    )
    assert readout.train_candidate_ids == ("TRAIN_A", "TRAIN_B")
    readout_ref = write_json(co_root / "readout.json", readout.model_dump(mode="json"))
    spec["readout"]["sha256"] = readout_ref["sha256"]
    spec_ref = bound(write_json(co_root / "spec.json", spec))

    scores = celloracle_scores(public, spec_ref, Path("/"))
    baseline = train_mean_scores(public)
    unsupported = public.unsupported_candidate_ids[0]
    for target in public.target_ids:
        co_score = next(
            r.hit_score
            for r in scores.scores
            if r.pert == unsupported and r.pheno == target
        )
        base_score = next(
            r.hit_score
            for r in baseline.scores
            if r.pert == unsupported and r.pheno == target
        )
        assert co_score == pytest.approx(base_score)


def test_npz_control_matrix_and_direct_bio_agent_round_trip(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    public = fixture["public"]
    co_root = fixture["root"] / "celloracle"
    spec = json.loads((co_root / "spec.json").read_text())
    control = json.loads((co_root / "control.json").read_text())

    npz_path = co_root / "control.npz"
    np.savez(
        npz_path,
        cell_context=control["cell_context"],
        control_label=control["control_label"],
        feature_ids=np.asarray(control["feature_ids"]),
        cells=np.asarray(control["cells"], dtype=float),
    )
    import hashlib

    npz_sha = "sha256:" + hashlib.sha256(npz_path.read_bytes()).hexdigest()
    spec["control"] = {"path": "control.npz", "sha256": npz_sha}
    spec_ref = write_json(co_root / "spec.json", spec)

    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    agent = DirectBioAgent()
    agent.setup({"mode": "celloracle", "artifacts": {public.unit_id: spec_ref}})
    response = agent.solve(PerturbHDBenchmark().public_task(task))
    assert response.metadata["execution_mode"] == "offline_celloracle"
    artifact = CandidateScores.model_validate_json(response.answer)
    assert artifact.method.kind == "celloracle"
    assert artifact.method.control_digest == npz_sha
    assert artifact.method.feature_axis_digest == canonical_digest(spec["feature_ids"])

    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    result = scorer.score(task, response)
    assert result.correct is None and result.score is not None
    assert result.metadata["method"]["kind"] == "celloracle"


@pytest.mark.parametrize(
    "damage", ["base_grn", "control", "readout", "escape", "missing_tf"]
)
def test_tampered_or_incomplete_celloracle_inputs_fail_closed(tmp_path, damage):
    fixture = create_fixture(tmp_path / "fixture")
    public = fixture["public"]
    co_root = fixture["root"] / "celloracle"
    spec = json.loads((co_root / "spec.json").read_text())

    if damage in {"base_grn", "control", "readout"}:
        target_file = co_root / f"{damage}.json"
        target_file.write_bytes(target_file.read_bytes() + b" ")
        ref = bound(fixture["celloracle"])
        with pytest.raises(ValueError, match="digest mismatch"):
            celloracle_scores(public, ref, Path("/"))
        return

    if damage == "escape":
        outside = fixture["root"] / "outside.json"
        outside_ref = write_json(outside, {"schema_version": 1})
        spec["base_grn"] = {"path": "../outside.json", "sha256": outside_ref["sha256"]}
        ref = bound(write_json(co_root / "spec.json", spec))
        with pytest.raises(ValueError, match="escapes"):
            celloracle_scores(public, ref, Path("/"))
        return

    if damage == "missing_tf":
        grn = json.loads((co_root / "base_grn.json").read_text())
        grn["regulators_by_target"] = {
            k: [r for r in v if r != "GENE00"]
            for k, v in grn["regulators_by_target"].items()
        }
        grn_ref = write_json(co_root / "base_grn.json", grn)
        spec["base_grn"]["sha256"] = grn_ref["sha256"]
        cells = json.loads((co_root / "control.json").read_text())["cells"]
        readout = fit_celloracle_readout(
            public,
            feature_ids=spec["feature_ids"],
            control_cells=cells,
            regulators_by_target=grn["regulators_by_target"],
        )
        readout_ref = write_json(
            co_root / "readout.json", readout.model_dump(mode="json")
        )
        spec["readout"]["sha256"] = readout_ref["sha256"]
        ref = bound(write_json(co_root / "spec.json", spec))
        with pytest.raises(ValueError, match="unsupported_candidate_ids"):
            celloracle_scores(public, ref, Path("/"))


def test_celloracle_biomethod_rejects_missing_or_mixed_state_identities():
    sha = "sha256:" + "a" * 64
    valid = CellOracleMethod(
        name="celloracle_grn_ridge",
        source_revision="v1",
        base_grn_sha256=sha,
        readout_sha256=sha,
        feature_axis_digest=sha,
        control_digest=sha,
        control_label="non-targeting",
        control_cells=64,
        ridge_alpha=10.0,
        propagation_steps=3,
    )
    assert valid.kind == "celloracle"
    with pytest.raises(ValueError, match="Field required"):
        CellOracleMethod(
            name="celloracle_grn_ridge",
            source_revision="v1",
            base_grn_sha256=sha,
        )
    with pytest.raises(ValueError, match="Extra inputs"):
        CellOracleMethod(
            name="celloracle_grn_ridge",
            source_revision="v1",
            base_grn_sha256=sha,
            readout_sha256=sha,
            feature_axis_digest=sha,
            control_digest=sha,
            control_label="non-targeting",
            control_cells=64,
            ridge_alpha=10.0,
            propagation_steps=3,
            checkpoint_sha256=sha,
        )


def test_packaged_bio_schemas_match_updated_celloracle_models():
    from alphadiana.bio.schema_export import snapshots

    for path, text in snapshots().items():
        assert json.loads(path.read_text()) == json.loads(text)


@pytest.mark.parametrize("mode", ["train_mean", "artifact"])
def test_legacy_bio_v1_method_wire_shape(tmp_path, mode):
    # Durable: strict v1 readers reject new keys even when their values are null.
    # Reviewed 2026-11-18 against the pre-CellOracle v1 schema.
    fixture = create_fixture(tmp_path / "fixture")
    options = {"mode": mode}
    if mode == "artifact":
        options["artifacts"] = {fixture["public"].unit_id: fixture["captured"]}
    benchmark = PerturbHDBenchmark()
    task = benchmark.load_tasks({"manifest": fixture["manifest"]})[0]
    agent = DirectBioAgent()
    agent.setup(options)
    payload = json.loads(agent.solve(benchmark.public_task(task)).answer)
    assert payload["protocol"] == "bio.candidate_scores.v1"
    assert set(payload["method"]) == {
        "kind",
        "name",
        "source_revision",
        "checkpoint_sha256",
        "model_spec_digest",
        "readout_sha256",
        "feature_axis_digest",
        "control_digest",
        "control_label",
        "predicted_cells_per_candidate",
        "control_cells",
        "precheck_digest",
    }


@pytest.mark.parametrize(
    "changed", ["control", "base_grn", "ridge_alpha", "propagation_steps"]
)
def test_readout_rejects_different_hash_valid_fit_inputs(tmp_path, changed):
    # Durable: independently valid files must still belong to one fit.
    # Reviewed 2026-11-18.
    fixture = create_fixture(tmp_path / "fixture")
    root = fixture["root"] / "celloracle"
    spec = json.loads((root / "spec.json").read_text())
    if changed == "control":
        value = json.loads((root / "control.json").read_text())
        value["cells"][0][0] *= 2
        spec[changed]["sha256"] = write_json(root / "control.json", value)["sha256"]
    elif changed == "base_grn":
        value = json.loads((root / "base_grn.json").read_text())
        value["regulators_by_target"]["READOUT_A"].remove("GENE00")
        spec[changed]["sha256"] = write_json(root / "base_grn.json", value)["sha256"]
    else:
        spec[changed] = {"ridge_alpha": 11.0, "propagation_steps": 4}[changed]
    ref = bound(write_json(root / "spec.json", spec))
    with pytest.raises(ValueError, match="readout fit inputs"):
        celloracle_scores(fixture["public"], ref, Path("/"))


def test_readout_rejects_modified_train_examples_or_subset_train_tfs(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    public = fixture["public"]
    root = fixture["root"] / "celloracle"
    ref = bound(fixture["celloracle"])

    # Changing public.train_examples invalidates fit_inputs_digest on replay.
    modified_public = public.model_copy(
        update={
            "train_examples": tuple(
                r.model_copy(update={"mean_diff": r.mean_diff + 1.0})
                for r in public.train_examples
            )
        }
    )
    with pytest.raises(ValueError, match="readout fit inputs"):
        celloracle_scores(modified_public, ref, Path("/"))

    readout = json.loads((root / "readout.json").read_text())
    spec = json.loads((root / "spec.json").read_text())
    updated = {**readout, "readout_alpha": readout["readout_alpha"] * 2}
    spec["readout"]["sha256"] = write_json(root / "readout.json", updated)["sha256"]
    spec_ref = bound(write_json(root / "spec.json", spec))
    with pytest.raises(ValueError, match="readout fit inputs"):
        celloracle_scores(public, spec_ref, Path("/"))

    # A readout claiming only a subset of active training TFs is rejected.
    readout["train_candidate_ids"] = ["TRAIN_A"]
    readout_ref = write_json(root / "readout.json", readout)
    spec["readout"]["sha256"] = readout_ref["sha256"]
    spec_ref = bound(write_json(root / "spec.json", spec))
    with pytest.raises(ValueError, match="active training TFs"):
        celloracle_scores(public, spec_ref, Path("/"))


def test_saved_artifact_mode_and_scorer_reject_unverified_celloracle_payload(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    public = fixture["public"]
    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    scores = celloracle_scores(public, bound(fixture["celloracle"]), Path("/"))
    saved_ref = write_json(
        fixture["root"] / "raw-celloracle.json", scores.model_dump(mode="json")
    )

    agent = DirectBioAgent()
    agent.setup({"mode": "artifact", "artifacts": {public.unit_id: saved_ref}})
    with pytest.raises(ValueError, match="dedicated mode"):
        agent.solve(PerturbHDBenchmark().public_task(task))

    from alphadiana.harness.base import AgentResponse

    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    fake_response = AgentResponse(
        answer=scores.model_dump_json(),
        raw_output=scores.model_dump_json(),
        metadata={"execution_mode": "offline_saved_artifact"},
    )
    with pytest.raises(ValueError, match="verified offline_celloracle execution"):
        scorer.score(task, fake_response)
