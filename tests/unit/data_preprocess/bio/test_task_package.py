from __future__ import annotations

from dataclasses import replace

import pytest

from alphadiana.data_preprocess.bio import (
    TASK_PACKAGE_SCHEMA_VERSION,
    CandidateKey,
    TaskPackage,
    check_state_compatibility,
)


def _package(*rows: CandidateKey) -> TaskPackage:
    return TaskPackage(
        task_id="perturb-hd-g1",
        upstream_revision="upstream-commit",
        split="seed-1",
        evaluation_index=rows,
        evaluator_contract_digest="sha256:evaluator-contract",
        datasets=("k562",),
        budget_fraction=0.05,
        fdr_target=0.20,
    )


def test_manifest_is_label_free_and_digest_is_deterministic() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))

    manifest = package.manifest()

    assert package.digest == package.digest
    assert manifest["schema_version"] == TASK_PACKAGE_SCHEMA_VERSION == 2
    assert manifest["evaluation_index"] == [{"pert": "STAT1", "pheno": "IFN_GAMMA_RESPONSE"}]
    assert "state" not in str(manifest).lower()
    assert "checkpoint" not in str(manifest).lower()
    assert "label" not in str(manifest).lower()
    assert "hit" not in str(manifest).lower()


def test_manifest_locks_the_complete_schema_v2_identity() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))

    assert set(package.manifest()) == {
        "schema_version",
        "task_id",
        "upstream_revision",
        "split",
        "evaluation_index",
        "evaluator_contract_digest",
        "datasets",
        "budget_fraction",
        "fdr_target",
    }


def test_schema_v2_manifest_round_trips_without_model_identity() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))

    restored = TaskPackage.from_manifest(package.manifest())

    assert restored == package
    assert restored.digest == package.digest


def test_schema_v1_manifest_is_rejected_with_migration_guidance() -> None:
    manifest = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE")).manifest()
    manifest["schema_version"] = 1
    manifest["state_checkpoint_revision"] = "state-revision"

    with pytest.raises(ValueError, match="schema version 1 embeds STATE model identity"):
        TaskPackage.from_manifest(manifest)


def test_schema_v2_rejects_model_identity_as_an_unknown_field() -> None:
    manifest = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE")).manifest()
    manifest["model_revision"] = "state-revision"

    with pytest.raises(ValueError, match="unknown=.*model_revision"):
        TaskPackage.from_manifest(manifest)


def test_result_affecting_task_fields_remain_in_the_digest() -> None:
    first = CandidateKey("STAT1", "IFN_GAMMA_RESPONSE")
    second = CandidateKey("IRF1", "IFN_GAMMA_RESPONSE")
    package = _package(first, second)
    mutations = (
        replace(package, task_id="other-task"),
        replace(package, upstream_revision="other-upstream"),
        replace(package, split="seed-2"),
        replace(package, evaluation_index=(first,)),
        replace(package, evaluation_index=(first, CandidateKey("IRF2", first.pheno))),
        replace(package, evaluation_index=tuple(reversed(package.evaluation_index))),
        replace(package, evaluator_contract_digest="sha256:other-contract"),
        replace(package, datasets=("rpe1",)),
        replace(package, budget_fraction=0.10),
        replace(package, fdr_target=0.10),
    )

    assert all(mutated.digest != package.digest for mutated in mutations)


@pytest.mark.parametrize(
    ("mutation", "error", "message"),
    [
        (lambda manifest: manifest.update({1: "bad"}), TypeError, "field names"),
        (lambda manifest: manifest.update(schema_version=True), ValueError, "schema_version"),
        (lambda manifest: manifest.update(budget_fraction=True), TypeError, "must be a number"),
        (lambda manifest: manifest.update(datasets="k562"), TypeError, "list of strings"),
        (lambda manifest: manifest.update(evaluation_index={}), TypeError, "must be a list"),
        (lambda manifest: manifest.pop("split"), ValueError, "missing=.*split"),
    ],
)
def test_malformed_schema_v2_manifests_fail_with_contract_errors(
    mutation, error: type[Exception], message: str
) -> None:
    manifest = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE")).manifest()
    mutation(manifest)

    with pytest.raises(error, match=message):
        TaskPackage.from_manifest(manifest)


def test_duplicate_evaluation_rows_fail_closed() -> None:
    row = CandidateKey("STAT1", "IFN_GAMMA_RESPONSE")
    with pytest.raises(ValueError, match="duplicate"):
        _package(row, row)


def test_compatibility_reports_missing_without_shrinking_index() -> None:
    package = _package(
        CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"),
        CandidateKey("IRF1", "IFN_GAMMA_RESPONSE"),
    )

    report = check_state_compatibility(
        package,
        {"STAT1", "UNUSED"},
        checkpoint_revision="state-revision",
    )

    assert report.missing_perturbations == ("IRF1",)
    assert report.unused_checkpoint_perturbations == ("UNUSED",)
    assert len(package.evaluation_index) == 2
    with pytest.raises(ValueError, match="frozen evaluation index"):
        report.require_compatible()


def test_checkpoint_identity_belongs_only_to_the_compatibility_report() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))

    first = check_state_compatibility(
        package,
        {"STAT1"},
        checkpoint_revision="checkpoint-a",
        checkpoint_training_perturbations=(),
    )
    second = check_state_compatibility(
        package,
        {"STAT1"},
        checkpoint_revision="checkpoint-b",
        checkpoint_training_perturbations=(),
    )

    assert first.task_package_digest == second.task_package_digest == package.digest
    assert first.checkpoint_revision == "checkpoint-a"
    assert second.checkpoint_revision == "checkpoint-b"


def test_compatible_report_passes() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))
    report = check_state_compatibility(
        package,
        {"STAT1"},
        checkpoint_revision="state-revision",
        checkpoint_training_perturbations=(),
    )

    assert report.compatible
    report.require_compatible()


def test_missing_training_provenance_is_incompatible() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))
    report = check_state_compatibility(
        package,
        {"STAT1"},
        checkpoint_revision="state-revision",
    )

    assert report.training_overlap_perturbations is None
    assert not report.compatible
    with pytest.raises(ValueError, match="provenance was not supplied"):
        report.require_compatible()


def test_declared_training_overlap_is_incompatible() -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))
    report = check_state_compatibility(
        package,
        {"STAT1"},
        checkpoint_revision="state-revision",
        checkpoint_training_perturbations={"STAT1"},
    )

    assert not report.compatible
    with pytest.raises(ValueError, match="training data overlaps"):
        report.require_compatible()


@pytest.mark.parametrize("value", ["STAT1", b"STAT1"])
def test_scalar_perturbation_collections_are_rejected(value: str | bytes) -> None:
    package = _package(CandidateKey("STAT1", "IFN_GAMMA_RESPONSE"))

    with pytest.raises(TypeError, match="iterable of strings"):
        check_state_compatibility(
            package,
            value,
            checkpoint_revision="state-revision",
            checkpoint_training_perturbations=(),
        )
    with pytest.raises(TypeError, match="iterable of strings"):
        check_state_compatibility(
            package,
            {"STAT1"},
            checkpoint_revision="state-revision",
            checkpoint_training_perturbations=value,
        )
