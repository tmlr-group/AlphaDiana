"""Fixed stdin/stdout entrypoint for one protected profile-prediction evaluator image.

This module sits alongside :mod:`alphadiana.scorer.bio.image_entrypoint` so that
the frozen PerturbHD ranking grader digest remains unchanged. Ground truth
(``true_profiles``, ``ctrl_mean``, ``train_mean``, ``de_indices``) lives
exclusively inside the protected evaluator image and is never emitted.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import numpy as np

from .profile_metrics import (
    ProfileAggregateMetrics,
    compute_baseline_improvements,
    evaluate_profile_predictions,
    select_de_genes,
)
from .profile_models import ProfileSubmission, normalize_sha256_digest

PROTECTED_PROFILE_BUNDLE_PATH = Path("/opt/profile-pred/evaluator-bundle.json")
MAX_PROFILE_SUBMISSIONS_PER_REQUEST = 4
MAX_PROFILE_BATCH_VALUES = 60_000_000

_BUNDLE_REQUIRED_KEYS = frozenset(
    {
        "schema_version",
        "unit_id",
        "grading_config_digest",
        "gene_axis_digest",
        "n_genes",
        "top_k_de",
        "de_exclude_dropouts",
        "des_status",
        "perturbation_ids",
        "ctrl_mean",
        "train_mean",
        "true_profiles",
        "de_indices",
    }
)
_BUNDLE_OPTIONAL_KEYS = frozenset({"de_selection_method"})


@dataclass(frozen=True)
class _ParsedBundle:
    gene_axis_digest: str
    n_genes: int
    perturbation_ids: tuple[str, ...]
    ctrl_mean: np.ndarray
    true_matrix: np.ndarray
    de_indices: tuple[np.ndarray, ...]
    baselines: Mapping[str, ProfileAggregateMetrics]


def _parse_protected_bundle(bundle: object) -> _ParsedBundle:
    protected = _mapping(bundle, "protected profile evaluator bundle")
    actual_keys = set(protected)
    missing = _BUNDLE_REQUIRED_KEYS - actual_keys
    unknown = actual_keys - (_BUNDLE_REQUIRED_KEYS | _BUNDLE_OPTIONAL_KEYS)
    if missing or unknown:
        raise ValueError("protected profile evaluator bundle has an unexpected schema")
    if (
        isinstance(protected["schema_version"], bool)
        or protected["schema_version"] != 1
        or not isinstance(protected["unit_id"], str)
    ):
        raise ValueError("protected profile evaluator bundle has invalid identity")
    if not protected["unit_id"].strip():
        raise ValueError("protected profile evaluator bundle unit_id must be non-empty")

    normalize_sha256_digest(
        protected["grading_config_digest"],
        field_name="grading_config_digest",
    )
    gene_axis_digest = normalize_sha256_digest(
        protected["gene_axis_digest"],
        field_name="gene_axis_digest",
    )

    n_genes = _positive_int(protected["n_genes"], "n_genes")
    top_k_de = _positive_int(protected["top_k_de"], "top_k_de")
    if top_k_de < 2 or top_k_de > n_genes:
        raise ValueError("top_k_de must satisfy 2 <= top_k_de <= n_genes")

    des_status = protected["des_status"]
    if des_status != "deferred":
        raise ValueError("mean-profile evaluator only supports des_status='deferred'")

    de_selection_method = protected.get("de_selection_method", "ttest")
    if de_selection_method not in ("ttest", "abs_delta"):
        raise ValueError("de_selection_method must be 'ttest' or 'abs_delta'")
    de_exclude_dropouts = protected["de_exclude_dropouts"]
    if not isinstance(de_exclude_dropouts, bool):
        raise TypeError("de_exclude_dropouts must be a bool")

    raw_perts = protected["perturbation_ids"]
    if not isinstance(raw_perts, list) or len(raw_perts) < 2:
        raise ValueError("protected bundle requires at least 2 perturbation_ids")
    perturbation_ids: list[str] = []
    for pert in raw_perts:
        if not isinstance(pert, str) or not pert.strip():
            raise ValueError("protected bundle perturbation_ids must be non-empty strings")
        perturbation_ids.append(pert)
    if len(set(perturbation_ids)) != len(perturbation_ids):
        raise ValueError("protected bundle contains duplicate perturbation_ids")

    ctrl_mean = _vector(protected["ctrl_mean"], n_genes, "ctrl_mean")
    train_mean = _vector(protected["train_mean"], n_genes, "train_mean")

    raw_true = _mapping(protected["true_profiles"], "true_profiles")
    if set(raw_true) != set(perturbation_ids):
        raise ValueError("true_profiles keys must exactly match perturbation_ids")
    true_matrix = np.empty((len(perturbation_ids), n_genes), dtype=np.float64)
    for row_idx, pert in enumerate(perturbation_ids):
        true_matrix[row_idx] = _vector(raw_true[pert], n_genes, "true_profiles")

    raw_de = protected["de_indices"]
    de_indices: list[np.ndarray] = []
    if raw_de is None:
        if de_selection_method != "abs_delta":
            raise ValueError("de_selection_method='ttest' requires explicit de_indices")
        for i in range(len(perturbation_ids)):
            de_indices.append(
                select_de_genes(
                    ctrl_mean,
                    true_matrix[i],
                    top_k=top_k_de,
                    method="abs_delta",
                    exclude_dropouts=de_exclude_dropouts,
                )
            )
    else:
        de_map = _mapping(raw_de, "de_indices")
        if set(de_map) != set(perturbation_ids):
            raise ValueError("de_indices keys must exactly match perturbation_ids")
        for row_idx, pert in enumerate(perturbation_ids):
            indices = de_map[pert]
            if not isinstance(indices, list) or len(indices) != top_k_de:
                raise ValueError("each de_indices entry must be a list of length top_k_de")
            if any(isinstance(v, bool) or not isinstance(v, int) for v in indices):
                raise TypeError("de_indices entries must be integers")
            arr_idx = np.asarray(indices, dtype=np.int64)
            if de_selection_method == "abs_delta":
                expected_idx = select_de_genes(
                    ctrl_mean,
                    true_matrix[row_idx],
                    top_k=top_k_de,
                    method="abs_delta",
                    exclude_dropouts=de_exclude_dropouts,
                )
                if not np.array_equal(arr_idx, expected_idx):
                    raise ValueError("de_indices do not match declared abs_delta selection")
            de_indices.append(arr_idx)

    # Compute protected baselines using zero-copy broadcast views to keep peak RSS low.
    n_perts = len(perturbation_ids)
    cell_mean_view = np.broadcast_to(ctrl_mean[None, :], (n_perts, n_genes))
    train_mean_view = np.broadcast_to(train_mean[None, :], (n_perts, n_genes))

    cell_mean_metrics = evaluate_profile_predictions(
        ctrl_mean,
        true_matrix,
        cell_mean_view,
        de_indices,
        des_status="deferred",
        on_constant_pred_delta="zero",
    )
    train_mean_metrics = evaluate_profile_predictions(
        ctrl_mean,
        true_matrix,
        train_mean_view,
        de_indices,
        des_status="deferred",
        on_constant_pred_delta="zero",
    )
    return _ParsedBundle(
        gene_axis_digest=gene_axis_digest,
        n_genes=n_genes,
        perturbation_ids=tuple(perturbation_ids),
        ctrl_mean=ctrl_mean,
        true_matrix=true_matrix,
        de_indices=tuple(de_indices),
        baselines={"cell_mean": cell_mean_metrics, "train_mean": train_mean_metrics},
    )


def _evaluate_parsed_bundle(
    parsed: _ParsedBundle,
    request: object,
    *,
    consume_request: bool = False,
) -> dict[str, object]:
    payload = _mapping(request, "evaluator request")
    if (
        set(payload) != {"schema_version", "submissions"}
        or isinstance(payload["schema_version"], bool)
        or payload["schema_version"] != 1
    ):
        raise ValueError("evaluator request has an unexpected schema")
    submissions = _mapping(payload["submissions"], "evaluator submissions")
    if not submissions:
        raise ValueError("evaluator request has no submissions")
    if len(submissions) > MAX_PROFILE_SUBMISSIONS_PER_REQUEST:
        raise ValueError(
            f"evaluator request exceeds maximum batch size ({MAX_PROFILE_SUBMISSIONS_PER_REQUEST})"
        )
    total_values = len(submissions) * len(parsed.perturbation_ids) * parsed.n_genes
    if total_values > MAX_PROFILE_BATCH_VALUES:
        raise ValueError(
            f"evaluator request exceeds decoded batch value limit ({MAX_PROFILE_BATCH_VALUES})"
        )

    aggregates: dict[str, dict[str, float | str | None]] = {}
    improvements: dict[str, dict[str, dict[str, float | None]]] = {}
    names = list(submissions)
    for name in names:
        if not isinstance(name, str) or not name:
            raise ValueError("evaluator submission name is malformed")
        raw_submission = submissions.pop(name) if consume_request else submissions[name]  # type: ignore[attr-defined]
        pred_matrix = ProfileSubmission.matrix_from_wire(
            raw_submission,
            parsed.perturbation_ids,
            expected_gene_axis_digest=parsed.gene_axis_digest,
            expected_n_genes=parsed.n_genes,
        )
        del raw_submission
        metrics = evaluate_profile_predictions(
            parsed.ctrl_mean,
            parsed.true_matrix,
            pred_matrix,
            parsed.de_indices,
            des_status="deferred",
            on_constant_pred_delta="zero",
        )
        del pred_matrix
        aggregates[name] = metrics.to_wire()
        improvements[name] = {
            baseline_name: compute_baseline_improvements(metrics, baseline_metrics)
            for baseline_name, baseline_metrics in parsed.baselines.items()
        }

    return {
        "schema_version": 1,
        "aggregates": aggregates,
        "baselines": {name: value.to_wire() for name, value in parsed.baselines.items()},
        "improvements_over_baselines": improvements,
    }


def evaluate_profile_request(bundle: object, request: object) -> dict[str, object]:
    """Evaluate complete profile submissions and return aggregate metrics + baselines only."""
    parsed = _parse_protected_bundle(bundle)
    return _evaluate_parsed_bundle(parsed, request, consume_request=False)


def main(
    *,
    bundle_path: Path = PROTECTED_PROFILE_BUNDLE_PATH,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
) -> int:
    """Run the protected profile evaluator without exposing error details."""
    try:
        with bundle_path.open(encoding="utf-8") as bundle_stream:
            raw_bundle = json.load(bundle_stream)
        parsed = _parse_protected_bundle(raw_bundle)
        # Release decoded Python float lists from the bundle before parsing stdin.
        del raw_bundle
        request = json.load(stdin)
        result = _evaluate_parsed_bundle(parsed, request, consume_request=True)
        json.dump(result, stdout, allow_nan=False, separators=(",", ":"), sort_keys=True)
        stdout.write("\n")
        return 0
    except Exception:  # noqa: BLE001 - intentional fail-closed redaction boundary
        return 1


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise TypeError(f"{label} must be an object")
    return value


def _positive_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{label} must be an integer")
    if value <= 0:
        raise ValueError(f"{label} must be positive")
    return value


def _vector(value: object, expected_len: int, label: str) -> np.ndarray:
    if not isinstance(value, list) or len(value) != expected_len:
        raise ValueError(f"{label} must be a list of length {expected_len}")
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in value):
        raise TypeError(f"{label} entries must be real numbers")
    try:
        arr = np.asarray(value, dtype=np.float64)
    except OverflowError:
        raise ValueError(f"{label} contains non-finite values") from None
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{label} contains non-finite values")
    return arr


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "MAX_PROFILE_BATCH_VALUES",
    "MAX_PROFILE_SUBMISSIONS_PER_REQUEST",
    "PROTECTED_PROFILE_BUNDLE_PATH",
    "evaluate_profile_request",
    "main",
]
