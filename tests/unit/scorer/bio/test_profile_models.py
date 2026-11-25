"""Validation tests for ProfileSubmission and canonical gene_axis_digest."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from alphadiana.scorer.bio import (
    ProfileSubmission,
    compute_gene_axis_digest,
)

GENES = ("GENE_A", "GENE_B", "GENE_C", "GENE_D")
GENE_DIGEST = compute_gene_axis_digest(GENES)
INDEX = ("PERT_1", "PERT_2", "PERT_3")


def _valid_predictions() -> dict[str, list[float]]:
    return {
        "PERT_3": [3.0, 3.1, 3.2, 3.3],
        "PERT_1": [1.0, 1.1, 1.2, 1.3],
        "PERT_2": [2.0, 2.1, 2.2, 2.3],
    }


def test_gene_axis_digest_matches_state_models_convention() -> None:
    mapping_path = (
        Path(__file__).resolve().parents[4]
        / "alphadiana"
        / "data_preprocess"
        / "bio"
        / "public_mappings"
        / "sha256-e6573937495f66aaf442fc056560bc7635eaa41799cfd57cfa7ee8d70c0761ec.json"
    )
    payload = json.loads(mapping_path.read_text(encoding="utf-8"))
    digest = compute_gene_axis_digest(payload["gene_axis"])
    assert digest == "sha256:bb46733cdd1fc9b536d3ae9b5abfcb46442eb408866ca849b1fa19dd81630fd1"


def test_profile_submission_validates_reorders_and_roundtrips() -> None:
    sub = ProfileSubmission.validate(
        _valid_predictions(),
        INDEX,
        gene_axis_digest=GENE_DIGEST,
        expected_gene_axis_digest=GENE_DIGEST.removeprefix("sha256:"),
        expected_n_genes=len(GENES),
        gene_names=GENES,
    )
    assert sub.perturbation_ids == INDEX
    assert sub.n_genes == 4
    assert sub.gene_axis_digest == GENE_DIGEST
    assert sub.to_matrix().shape == (3, 4)
    assert sub.to_matrix()[0].tolist() == [1.0, 1.1, 1.2, 1.3]

    wire = sub.to_wire()
    restored = ProfileSubmission.from_wire(
        wire,
        INDEX,
        expected_gene_axis_digest=GENE_DIGEST,
        expected_n_genes=4,
    )
    assert restored == sub

    # Regression test for F8: one-shot generators for gene_names, evaluation_index,
    # and predicted vectors must be materialized once without exhausting length checks.
    sub_iter = ProfileSubmission.validate(
        {k: (val for val in vec) for k, vec in _valid_predictions().items()},
        (pert for pert in INDEX),
        gene_axis_digest=GENE_DIGEST,
        expected_gene_axis_digest=GENE_DIGEST,
        gene_names=(gene for gene in GENES),
    )
    assert sub_iter == sub


def test_profile_submission_rejects_gene_axis_mismatch() -> None:
    wrong_digest = compute_gene_axis_digest(("GENE_B", "GENE_A", "GENE_C", "GENE_D"))
    with pytest.raises(ValueError, match="gene_axis_digest does not match"):
        ProfileSubmission.validate(
            _valid_predictions(),
            INDEX,
            gene_axis_digest=wrong_digest,
            expected_gene_axis_digest=GENE_DIGEST,
        )
    with pytest.raises(ValueError, match="gene_names does not match"):
        ProfileSubmission.validate(
            _valid_predictions(),
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
            gene_names=("GENE_B", "GENE_A", "GENE_C", "GENE_D"),
        )


def test_profile_submission_rejects_missing_or_extra_perturbations() -> None:
    missing = _valid_predictions()
    del missing["PERT_2"]
    with pytest.raises(ValueError, match=r"missing=1, extra=0"):
        ProfileSubmission.validate(
            missing,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
        )

    extra = _valid_predictions()
    extra["PERT_EXTRA"] = [0.0, 0.0, 0.0, 0.0]
    with pytest.raises(ValueError, match=r"missing=0, extra=1"):
        ProfileSubmission.validate(
            extra,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
        )

    with pytest.raises(ValueError, match="duplicate"):
        ProfileSubmission.validate(
            _valid_predictions(),
            ("PERT_1", "PERT_1"),
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
        )


@pytest.mark.parametrize("bad_val", [math.nan, math.inf, -math.inf])
def test_profile_submission_rejects_non_finite_vectors(bad_val: float) -> None:
    preds = _valid_predictions()
    preds["PERT_1"] = [1.0, bad_val, 1.2, 1.3]
    with pytest.raises(ValueError, match="non-finite"):
        ProfileSubmission.validate(
            preds,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
        )

    # Also test NumPy array path.
    preds_np = {k: np.asarray(v, dtype=np.float64) for k, v in _valid_predictions().items()}
    preds_np["PERT_2"][0] = bad_val
    with pytest.raises(ValueError, match="non-finite"):
        ProfileSubmission.validate(
            preds_np,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
        )


def test_profile_submission_rejects_shape_and_type_errors() -> None:
    bad_len = _valid_predictions()
    bad_len["PERT_2"] = [1.0, 2.0]
    with pytest.raises(ValueError, match="gene axis length"):
        ProfileSubmission.validate(
            bad_len,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
            expected_n_genes=4,
        )

    bad_bool = _valid_predictions()
    bad_bool["PERT_1"] = [True, 1.0, 2.0, 3.0]  # type: ignore[list-item]
    with pytest.raises(TypeError, match="real numbers"):
        ProfileSubmission.validate(
            bad_bool,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
        )

    # Regression test for F3: reject complex arrays (both finite and non-finite imaginary).
    for complex_vec in (
        np.array([1.0 + 2.0j, 3.0 + 4.0j, 5.0 + 0.0j, 6.0 + 0.0j], dtype=np.complex128),
        np.array([complex(1.0, math.inf), 2.0, 3.0, 4.0], dtype=np.complex128),
        [1.0 + 2.0j, 2.0, 3.0, 4.0],
    ):
        bad_complex = _valid_predictions()
        bad_complex["PERT_1"] = complex_vec  # type: ignore[assignment]
        with pytest.raises(TypeError, match="real numbers"):
            ProfileSubmission.validate(
                bad_complex,
                INDEX,
                gene_axis_digest=GENE_DIGEST,
                expected_gene_axis_digest=GENE_DIGEST,
            )


def test_profile_submission_bounds_oversized_iterables_on_host() -> None:
    """Regression test for F14: stop consuming iterables at expected_n_genes + 1."""
    consumed = 0

    def huge_generator():
        nonlocal consumed
        for i in range(1_000_000):
            consumed += 1
            yield float(i)

    preds = _valid_predictions()
    preds["PERT_1"] = huge_generator()  # type: ignore[assignment]
    with pytest.raises(ValueError, match="gene axis length"):
        ProfileSubmission.validate(
            preds,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
            expected_n_genes=4,
        )
    assert consumed == 5

    # Sized sequences check len() in O(1) before element conversion.
    class TrapSequence:
        def __len__(self) -> int:
            return 1_000_000

        def __iter__(self):
            raise AssertionError("oversized sequence should not be iterated")

        def __getitem__(self, idx: int) -> float:
            raise AssertionError("oversized sequence should not be indexed")

    from collections.abc import Sequence as AbcSequence

    AbcSequence.register(TrapSequence)
    preds_seq = _valid_predictions()
    preds_seq["PERT_1"] = TrapSequence()  # type: ignore[assignment]
    with pytest.raises(ValueError, match="gene axis length"):
        ProfileSubmission.validate(
            preds_seq,
            INDEX,
            gene_axis_digest=GENE_DIGEST,
            expected_gene_axis_digest=GENE_DIGEST,
            expected_n_genes=4,
        )
