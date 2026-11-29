"""Synthetic metric validity regression tests (no dependency on real datasets).

Encodes the central empirical insight of the expression-profile metric suite:
a trivial ``cell_mean`` predictor (``mu_pred == mu_ctrl``) scores near 1.0 on
all-gene Pearson (demonstrating why All-p is misleading), 0.0 on top-k delta
Pearson (p_delta_top20), and 0.5 (chance) on PDS.
"""

from __future__ import annotations

import numpy as np
import pytest

from alphadiana.data_preprocess.bio.profile import (
    PROFILE_DATASET_IDS,
    check_cell_mean_metric_validity,
    compute_cell_mean_predictions,
    compute_train_mean_predictions,
)
from alphadiana.scorer.bio import (
    compute_baseline_improvements,
    evaluate_profile_predictions,
    macro_average_datasets,
    select_de_genes,
)


def _synthetic_dataset(
    seed: int,
    *,
    n_genes: int = 200,
    n_train: int = 24,
    n_test: int = 12,
    top_k: int = 20,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[np.ndarray]]:
    """Generate a synthetic perturbation dataset with strong baseline variance."""
    rng = np.random.default_rng(seed)
    # Realistic log-expression baseline: wide variance across genes dominates shifts.
    ctrl_mean = np.exp(rng.normal(loc=0.5, scale=1.2, size=n_genes))
    # Shared perturbation drift (e.g. generic stress / proliferation response).
    shared_shift = np.zeros(n_genes, dtype=np.float64)
    shared_shift[:10] = rng.normal(loc=0.0, scale=0.25, size=10)

    def _sample_profiles(count: int) -> np.ndarray:
        profiles = np.empty((count, n_genes), dtype=np.float64)
        for i in range(count):
            specific = np.zeros(n_genes, dtype=np.float64)
            active = rng.choice(n_genes, size=top_k, replace=False)
            specific[active] = rng.normal(loc=0.0, scale=0.45, size=top_k)
            noise = rng.normal(loc=0.0, scale=0.03, size=n_genes)
            profiles[i] = ctrl_mean + shared_shift + specific + noise
        return profiles

    train_profiles = _sample_profiles(n_train)
    test_profiles = _sample_profiles(n_test)
    de_indices = [
        select_de_genes(ctrl_mean, test_profiles[i], top_k=top_k, method="abs_delta")
        for i in range(n_test)
    ]
    return ctrl_mean, train_profiles, test_profiles, de_indices


def test_cell_mean_validity_check_across_all_five_synthetic_datasets() -> None:
    per_dataset_cell_mean = {}
    per_dataset_train_mean = {}
    per_dataset_model = {}

    for offset, dataset_id in enumerate(PROFILE_DATASET_IDS):
        ctrl_mean, train_profiles, test_profiles, de_indices = _synthetic_dataset(100 + offset)
        test_ids = [f"{dataset_id}_p{i}" for i in range(test_profiles.shape[0])]

        # Cell-mean validity regression check (measured threshold on synthetic regime).
        report = check_cell_mean_metric_validity(
            ctrl_mean=ctrl_mean,
            true_profiles=test_profiles,
            de_indices=de_indices,
            min_all_gene_pearson=0.90,
            max_abs_p_delta=1e-12,
            max_pds_deviation=1e-12,
        )
        assert report.passed, f"cell_mean validity failed on {dataset_id}: {report}"
        assert report.metrics.all_gene_pearson > 0.90
        assert report.metrics.p_delta_top20 == 0.0
        assert report.metrics.pds == pytest.approx(0.5, abs=1e-12)
        assert report.metrics.des is None
        assert report.metrics.des_status == "deferred"

        # Verify explicit cell_mean and train_mean baseline builders match evaluator results.
        cm_preds = compute_cell_mean_predictions(ctrl_mean, test_ids)
        tm_preds = compute_train_mean_predictions(train_profiles, test_ids)
        cm_mat = np.vstack([cm_preds[p] for p in test_ids])
        tm_mat = np.vstack([tm_preds[p] for p in test_ids])

        cm_metrics = evaluate_profile_predictions(ctrl_mean, test_profiles, cm_mat, de_indices)
        tm_metrics = evaluate_profile_predictions(ctrl_mean, test_profiles, tm_mat, de_indices)
        assert cm_metrics == report.metrics
        # train_mean also outputs one vector per dataset => PDS is exact chance (0.5).
        assert tm_metrics.pds == pytest.approx(0.5, abs=1e-12)
        assert tm_metrics.all_gene_pearson > 0.90

        # An informative predictor (true delta * 0.7 + small noise) clearly beats both baselines.
        rng = np.random.default_rng(500 + offset)
        model_mat = ctrl_mean[None, :] + 0.7 * (test_profiles - ctrl_mean[None, :]) + rng.normal(
            0.0, 0.02, size=test_profiles.shape
        )
        model_metrics = evaluate_profile_predictions(
            ctrl_mean, test_profiles, model_mat, de_indices
        )
        assert model_metrics.p_delta_top20 > tm_metrics.p_delta_top20
        assert model_metrics.p_delta_top20 > 0.8
        assert model_metrics.pds > 0.9
        assert model_metrics.mae < cm_metrics.mae

        imp_cm = compute_baseline_improvements(model_metrics, cm_metrics)
        assert imp_cm["p_delta_top20"] is None
        assert imp_cm["pds"] is not None and imp_cm["pds"] > 0.0
        assert imp_cm["mae"] is not None and imp_cm["mae"] > 0.0

        per_dataset_cell_mean[dataset_id] = cm_metrics
        per_dataset_train_mean[dataset_id] = tm_metrics
        per_dataset_model[dataset_id] = model_metrics

    # Cross-dataset macro-average over all 5 datasets preserves the exact validity properties.
    macro_cm = macro_average_datasets(per_dataset_cell_mean)
    macro_tm = macro_average_datasets(per_dataset_train_mean)
    macro_model = macro_average_datasets(per_dataset_model)

    assert macro_cm.all_gene_pearson > 0.90
    assert macro_cm.p_delta_top20 == 0.0
    assert macro_cm.pds == pytest.approx(0.5, abs=1e-12)
    assert macro_tm.pds == pytest.approx(0.5, abs=1e-12)
    assert macro_model.p_delta_top20 > macro_tm.p_delta_top20
    assert macro_model.pds > 0.9
