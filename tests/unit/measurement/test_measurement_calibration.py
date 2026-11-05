"""Frozen calibration selection and label boundaries."""

from dataclasses import replace

import pytest

from alphadiana.measurement.calibration import (
    CalibrationManifest,
    CalibrationSample,
    request_digest,
)
from alphadiana.measurement.contracts import (
    JudgmentRequest,
    judgment_request_digest,
)


def sample(sample_id="one", item_id="item-one"):
    return CalibrationSample(sample_id, item_id, "a" * 64, True, "normalized_exact")


def test_manifest_roundtrip_binds_labels_selection_and_dataset():
    manifest = CalibrationManifest("b" * 40, (sample(),), (sample("two", "item-two"),))
    assert CalibrationManifest.from_dict(manifest.to_dict()) == manifest
    for changed in (
        replace(manifest, dataset_revision="c" * 40),
        replace(manifest, calibration=(replace(sample(), ground_truth_correct=False),)),
        replace(manifest, calibration=(replace(sample(), request_digest="d" * 64),)),
        replace(manifest, holdout=()),
    ):
        assert changed.digest != manifest.digest


def test_multiple_solver_responses_cannot_leak_one_item_across_splits():
    with pytest.raises(ValueError, match="item IDs overlap"):
        CalibrationManifest("b" * 40, (sample(),), (sample("other-solver"),))
    manifest = CalibrationManifest("b" * 40, (sample(), sample("other-solver")), ())
    assert len(manifest.calibration) == 2


def test_manifest_rejects_duplicate_samples_empty_calibration_and_floating_revision():
    with pytest.raises(ValueError, match="unique"):
        CalibrationManifest("b" * 40, (sample(), sample()), ())
    with pytest.raises(ValueError, match="empty"):
        CalibrationManifest("b" * 40, (), (sample(),))
    with pytest.raises(ValueError, match="immutable"):
        CalibrationManifest("main", (sample(),), ())


def test_manifest_labels_are_explicit_and_no_answer_is_incorrect():
    with pytest.raises(ValueError, match="boolean"):
        replace(sample(), ground_truth_correct=1)
    with pytest.raises(ValueError, match="no_answer"):
        replace(sample(), matching_rule="no_answer")
    assert not replace(
        sample(), matching_rule="no_answer", ground_truth_correct=False
    ).ground_truth_correct


def test_manifest_rejects_unknown_schema_fields():
    payload = CalibrationManifest("b" * 40, (sample(),), ()).to_dict()
    with pytest.raises(ValueError, match="fields"):
        CalibrationManifest.from_dict({**payload, "run_holdout": True})
    payload["calibration"][0]["reference_answer"] = "PRIVATE_REFERENCE_SENTINEL"
    with pytest.raises(TypeError):
        CalibrationManifest.from_dict(payload)


def test_request_gate_rejects_drift_duplicates_missing_and_holdout():
    request = JudgmentRequest("b" * 40, "one", 0, "Compute 2 + 2", "exactMatch", "4")
    other = replace(request, task_id="two", solver_record_digest=None)
    entry = CalibrationSample(
        request.sample_id, request.item_id, request_digest(request), True, "normalized_exact"
    )
    heldout = CalibrationSample(
        other.sample_id, other.item_id, request_digest(other), True, "normalized_exact"
    )
    manifest = CalibrationManifest("b" * 40, (entry,), (heldout,))
    manifest.validate_requests((request,))
    for requests, error in (
        ((request, request), "duplicate"),
        ((), "complete"),
        ((other,), "outside"),
        ((replace(request, scope="development", solver_record_digest=None),), "protected"),
        ((replace(request, scope="holdout", solver_record_digest=None),), "protected"),
        ((replace(request, problem="Changed problem", solver_record_digest=None),), "differs"),
    ):
        with pytest.raises(ValueError, match=error):
            manifest.validate_requests(requests)


def test_request_digest_uses_shared_utf8_canonicalization():
    request = JudgmentRequest("b" * 40, "item-é", 0, "café", "exactMatch", "réponse")
    assert request_digest(request) == judgment_request_digest(request)
    sample = CalibrationSample(
        request.sample_id,
        request.item_id,
        judgment_request_digest(request),
        True,
        "normalized_exact",
    )
    CalibrationManifest("b" * 40, (sample,), ()).validate_requests((request,))
