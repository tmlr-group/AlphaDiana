"""Golden-value and edge-case unit tests for pure profile prediction metrics."""

from __future__ import annotations

import math
import time

import numpy as np
import pytest

from alphadiana.scorer.bio.profile_metrics import (
    ProfileAggregateMetrics,
    all_gene_pearson,
    compute_baseline_improvements,
    delta_pearson_topk,
    des,
    evaluate_profile_predictions,
    improvement_over_baseline,
    macro_average_datasets,
    mae,
    pds,
    pds_per_perturbation,
    select_de_genes,
)


def test_delta_pearson_topk_golden_3_to_5_genes() -> None:
    # 5 genes; select top-3 indices [1, 3, 4].
    # delta_true[idx] = [2.0, 0.0, -2.0] (mean 0)
    # delta_pred[idx] = [4.0, 0.0, -4.0] (exact +2x scaling => r = +1.0)
    ctrl = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    true = np.array([9.0, 4.0, 3.0, 4.0, 3.0])
    pred = np.array([0.0, 6.0, 99.0, 4.0, 1.0])
    de_idx = [1, 3, 4]
    assert delta_pearson_topk(ctrl, true, pred, de_idx) == pytest.approx(1.0, abs=1e-12)

    # Opposite sign on DE genes => r = -1.0.
    pred_neg = np.array([0.0, -2.0, 99.0, 4.0, 9.0])
    assert delta_pearson_topk(ctrl, true, pred_neg, de_idx) == pytest.approx(-1.0, abs=1e-12)

    # Hand-computed partial correlation on 4 genes:
    # dt = [1, 2, 3, 4] (centered: [-1.5, -0.5, 0.5, 1.5], ss=5)
    # dp = [1, 3, 2, 4] (centered: [-1.5, 0.5, -0.5, 1.5], ss=5)
    # dot = 2.25 - 0.25 - 0.25 + 2.25 = 4.0 => r = 4.0 / 5.0 = 0.8
    ctrl4 = np.array([10.0, 10.0, 10.0, 10.0])
    true4 = ctrl4 + np.array([1.0, 2.0, 3.0, 4.0])
    pred4 = ctrl4 + np.array([1.0, 3.0, 2.0, 4.0])
    assert delta_pearson_topk(ctrl4, true4, pred4, [0, 1, 2, 3]) == pytest.approx(0.8, abs=1e-12)


def test_all_gene_pearson_golden() -> None:
    # true = [1, 2, 3, 4], pred = [1, 3, 2, 4] => r = 0.8
    assert all_gene_pearson([1.0, 2.0, 3.0, 4.0], [1.0, 3.0, 2.0, 4.0]) == pytest.approx(
        0.8, abs=1e-12
    )
    assert all_gene_pearson([1.0, 2.0, 3.0], [2.0, 4.0, 6.0]) == pytest.approx(1.0, abs=1e-12)


def test_mae_golden() -> None:
    # |1-1.5| + |2-1| + |3-3| + |4-5.5| = 0.5 + 1.0 + 0.0 + 1.5 = 3.0 => mean = 0.75
    assert mae([1.0, 2.0, 3.0, 4.0], [1.5, 1.0, 3.0, 5.5]) == pytest.approx(0.75, abs=1e-12)
    assert mae([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) == 0.0


def test_pds_golden_perfect_worst_partial_and_ties() -> None:
    # 3 perturbations x 3 genes
    true = np.array(
        [
            [0.0, 0.0, 0.0],
            [10.0, 0.0, 0.0],
            [0.0, 10.0, 0.0],
        ]
    )
    # Perfect match => PDS = 1.0
    assert pds(true, true) == pytest.approx(1.0, abs=1e-12)

    # Permuted cyclic shift (every prediction is closer to another truth than its own):
    # pred[0] = true[1]: dists to [0,1,2] = [10, 0, 20] => n_less=1 (j=1), score = 1 - 1/2 = 0.5
    # Wait: make pred[0] strictly farthest from true[0]:
    pred_worst = np.array(
        [
            [50.0, 50.0, 0.0],  # dist to true[0]=100, true[1]=90, true[2]=90 => n_less=2 => 0.0
            [-50.0, 50.0, 0.0],  # dist to true[1]=110, true[0]=100, true[2]=90 => n_less=2 => 0.0
            [50.0, -50.0, 0.0],  # dist to true[2]=110, true[0]=100, true[1]=90 => n_less=2 => 0.0
        ]
    )
    assert pds(true, pred_worst) == pytest.approx(0.0, abs=1e-12)

    # Exact tie handling (expected rank):
    # pred[0] = [5, 0, 0]: dist to true[0]=5, dist to true[1]=5, dist to true[2]=15
    # => n_less=0, n_tie_others=1 => expected_rank=0.5 => score = 1 - 0.5/2 = 0.75
    pred_tie = np.array(
        [
            [5.0, 0.0, 0.0],
            [10.0, 0.0, 0.0],  # exact => 1.0
            [0.0, 10.0, 0.0],  # exact => 1.0
        ]
    )
    per_pert = pds_per_perturbation(true, pred_tie)
    assert per_pert.tolist() == pytest.approx([0.75, 1.0, 1.0], abs=1e-12)
    assert pds(true, pred_tie) == pytest.approx((0.75 + 1.0 + 1.0) / 3.0, abs=1e-12)


def test_pds_identical_predictions_gives_exact_chance() -> None:
    true = np.array(
        [
            [1.0, 2.0, 3.0, 4.0],
            [2.0, 5.0, 1.0, 0.0],
            [0.0, 1.0, 9.0, 2.0],
            [4.0, 4.0, 4.0, 4.0],
        ]
    )
    # Any constant prediction across all perturbations averages to exact 0.5.
    const_pred = np.tile(np.array([1.5, 2.5, 3.5, 4.5]), (4, 1))
    assert pds(true, const_pred) == pytest.approx(0.5, abs=1e-12)

    # Also when all truths are identical (all distances tied).
    identical_true = np.tile(np.array([1.0, 2.0, 3.0]), (4, 1))
    assert pds(identical_true, identical_true) == pytest.approx(0.5, abs=1e-12)

    # Regression test for F5: constant-row fast path matches pairwise per-perturbation
    # ranks (including ties) and avoids O(N^2 * G) runtime on 500 x 5,045 baselines.
    tied_true = np.array(
        [
            [0.0, 0.0],  # dist to [1, 0] = 1
            [2.0, 0.0],  # dist to [1, 0] = 1 (tie!)
            [4.0, 0.0],  # dist to [1, 0] = 3
        ]
    )
    const_row = np.tile(np.array([1.0, 0.0]), (3, 1))
    assert pds_per_perturbation(tied_true, const_row).tolist() == pytest.approx(
        [0.75, 0.75, 0.0], abs=1e-12
    )

    rng = np.random.default_rng(7)
    big_true = rng.normal(size=(500, 5045))
    big_const = np.broadcast_to(rng.normal(size=5045)[None, :], (500, 5045)).copy()
    t0 = time.perf_counter()
    assert pds(big_true, big_const) == pytest.approx(0.5, abs=1e-12)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0

    # Regression test for F3 in metric functions: reject complex inputs.
    with pytest.raises(TypeError, match="real numbers"):
        mae([1.0 + 2.0j, 3.0], [1.0, 3.0])  # type: ignore[list-item]


def test_des_golden_and_edges() -> None:
    assert des({"G1", "G2", "G3"}, {"G1", "G2", "G3"}) == pytest.approx(1.0)
    # |T|=4, |P|=4, |T & P|=2 => F1 = 4 / 8 = 0.5
    assert des({"G1", "G2", "G3", "G4"}, {"G3", "G4", "G5", "G6"}) == pytest.approx(0.5)
    # |T|=3, |P|=5, |T & P|=2 => F1 = 4 / 8 = 0.5
    assert des([0, 1, 2], [1, 2, 3, 4, 5]) == pytest.approx(0.5)
    assert des({"G1", "G2"}, {"G3", "G4"}) == 0.0
    assert des({"G1", "G2"}, set()) == 0.0

    with pytest.raises(ValueError, match="must not be empty"):
        des(set(), {"G1"})
    with pytest.raises(ValueError, match="must not be empty"):
        des(set(), set())
    with pytest.raises(TypeError, match="bare strings"):
        des("G1", {"G1"})


def test_improvement_over_baseline_golden_and_zero_baseline() -> None:
    # Higher is better: (0.6 - 0.5) / 0.5 * 100 = +20%
    assert improvement_over_baseline(0.6, 0.5) == pytest.approx(20.0, abs=1e-12)
    # Lower is better (MAE): (0.20 - 0.15) / 0.20 * 100 = +25%
    assert improvement_over_baseline(0.15, 0.20, higher_is_better=False) == pytest.approx(
        25.0, abs=1e-12
    )
    # Negative baseline uses |baseline| denominator: (-0.2 - (-0.4)) / 0.4 * 100 = +50%
    assert improvement_over_baseline(-0.2, -0.4) == pytest.approx(50.0, abs=1e-12)

    with pytest.raises(ValueError, match="zero"):
        improvement_over_baseline(0.5, 0.0)
    assert improvement_over_baseline(0.5, 0.0, on_zero_baseline="none") is None


def test_select_de_genes_abs_delta_ttest_and_dropout_filter() -> None:
    # 1-D abs_delta with deterministic tie-breaking by ascending index.
    ctrl_1d = np.array([1.0, 1.0, 1.0, 1.0, 1.0])
    true_1d = np.array([1.5, 4.0, 1.0, -2.0, 2.0])  # |delta| = [0.5, 3.0, 0.0, 3.0, 1.0]
    selected = select_de_genes(ctrl_1d, true_1d, top_k=3)
    assert selected.tolist() == [1, 3, 4]

    # 2-D single-cell Welch t-test: gene 2 has huge consistent shift, gene 0 tiny shift.
    rng = np.random.default_rng(0)
    cells_ctrl = rng.normal(loc=0.0, scale=0.1, size=(20, 5))
    cells_true = rng.normal(loc=0.0, scale=0.1, size=(20, 5))
    cells_true[:, 2] += 5.0
    cells_true[:, 4] -= 3.0
    selected_2d = select_de_genes(cells_ctrl, cells_true, top_k=2, method="ttest")
    assert selected_2d.tolist() == [2, 4]

    # Dropout exclusion: gene 0 has ctrl=2.0, true=0.0 (dropout -> excluded),
    # gene 1 has ctrl=0.0, true=0.0 (true zero -> kept), gene 2 has true=1.5 (non-zero -> kept).
    c_drop = np.array([[2.0, 0.0, 0.0], [2.1, 0.0, 0.0], [1.9, 0.0, 0.0]])
    t_drop = np.array([[0.0, 0.0, 1.5], [0.0, 0.0, 1.6], [0.0, 0.0, 1.4]])
    no_drop = select_de_genes(c_drop, t_drop, top_k=2, method="ttest", exclude_dropouts=True)
    assert 0 not in no_drop.tolist()
    assert no_drop.tolist() == [2, 1]


def test_edge_cases_constant_vectors_k_gt_genes_and_non_finite() -> None:
    ctrl = np.array([1.0, 2.0, 3.0, 4.0])
    true = np.array([2.0, 4.0, 3.0, 1.0])

    # Constant predicted delta (cell_mean: pred == ctrl) raises by default.
    with pytest.raises(ValueError, match="constant"):
        delta_pearson_topk(ctrl, true, ctrl, [0, 1, 2])
    # Explicit on_constant="zero" returns 0.0 for constant predicted delta.
    assert delta_pearson_topk(ctrl, true, ctrl, [0, 1, 2], on_constant="zero") == 0.0
    # Constant true delta always raises.
    with pytest.raises(ValueError, match="constant"):
        delta_pearson_topk(ctrl, ctrl, true, [0, 1, 2], on_constant="zero")

    # Constant vectors in all_gene_pearson raise.
    with pytest.raises(ValueError, match="constant"):
        all_gene_pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0])
    with pytest.raises(ValueError, match="constant"):
        all_gene_pearson([1.0, 2.0, 3.0], [5.0, 5.0, 5.0])

    # k > n_genes raises.
    with pytest.raises(ValueError, match="top_k=5"):
        select_de_genes(ctrl, true, top_k=5)
    with pytest.raises(ValueError, match="exceeds gene count"):
        delta_pearson_topk(ctrl, true, true, [0, 1, 2, 3, 4])

    # NaN / Inf / all-NaN raise across all functions.
    for bad_val in (math.nan, math.inf, -math.inf):
        bad = np.array([bad_val, 2.0, 3.0, 4.0])
        with pytest.raises(ValueError, match="non-finite"):
            delta_pearson_topk(ctrl, true, bad, [0, 1, 2])
        with pytest.raises(ValueError, match="non-finite"):
            all_gene_pearson(true, bad)
        with pytest.raises(ValueError, match="non-finite"):
            mae(true, bad)
        with pytest.raises(ValueError, match="non-finite"):
            select_de_genes(ctrl, bad, top_k=2)
        with pytest.raises(ValueError, match="non-finite"):
            pds(np.vstack([true, true]), np.vstack([bad, true]))
        with pytest.raises(ValueError, match="finite"):
            improvement_over_baseline(bad_val, 0.5)

    all_nan = np.array([math.nan, math.nan, math.nan, math.nan])
    with pytest.raises(ValueError, match="non-finite"):
        mae(all_nan, true)

    # Fewer than 2 perturbations raises in pds.
    with pytest.raises(ValueError, match="at least 2"):
        pds(np.array([[1.0, 2.0]]), np.array([[1.0, 2.0]]))


def test_two_level_macro_aggregation_and_baseline_improvements() -> None:
    ctrl = np.array([10.0, 20.0, 30.0, 40.0])
    true = np.array(
        [
            [12.0, 20.0, 28.0, 41.0],
            [9.0, 23.0, 30.0, 38.0],
        ]
    )
    de_idx = [[0, 2, 3], [0, 1, 3]]
    cell_mean_pred = np.vstack([ctrl, ctrl])

    agg_perfect = evaluate_profile_predictions(ctrl, true, true, de_idx)
    agg_cm = evaluate_profile_predictions(ctrl, true, cell_mean_pred, de_idx)
    assert agg_perfect.p_delta_top20 == pytest.approx(1.0)
    assert agg_perfect.mae == pytest.approx(0.0)
    assert agg_perfect.pds == pytest.approx(1.0)
    assert agg_cm.p_delta_top20 == pytest.approx(0.0)
    assert agg_cm.pds == pytest.approx(0.5)

    imps = compute_baseline_improvements(agg_perfect, agg_cm)
    assert imps["p_delta_top20"] is None  # zero cell_mean baseline => None, never divides silently
    assert imps["pds"] == pytest.approx(100.0)
    assert imps["mae"] == pytest.approx(100.0)
    assert imps["des"] is None

    macro = macro_average_datasets({"ds1": agg_perfect, "ds2": agg_cm})
    assert isinstance(macro, ProfileAggregateMetrics)
    assert macro.p_delta_top20 == pytest.approx(0.5)
    assert macro.pds == pytest.approx(0.75)


def test_pds_chunked_blocks_match_exact_pairwise_across_block_boundary() -> None:
    """Verify row-blocked PDS (> 512 perturbations) matches exact pairwise L1 ranks."""
    from scipy.spatial.distance import cdist

    from alphadiana.scorer.bio.profile_metrics import pds_per_perturbation

    rng = np.random.default_rng(2026)
    ctrl = rng.normal(0.0, 1.0, size=12)
    true = rng.normal(0.0, 1.0, size=(600, 12))
    pred = true + rng.normal(0.0, 0.25, size=(600, 12))
    # Force an exact tie across row block 0 and row block 1.
    pred[550] = pred[10].copy()
    true[550] = true[10].copy()

    actual = pds_per_perturbation(true, pred, ctrl=ctrl)
    dist_mat = cdist(pred - ctrl[None, :], true - ctrl[None, :], metric="cityblock")
    d_self = np.diag(dist_mat)[:, None]
    expected_ranks = np.sum(dist_mat < d_self, axis=1) + 0.5 * (
        np.sum(dist_mat == d_self, axis=1) - 1
    )
    expected = 1.0 - expected_ranks / 599.0
    np.testing.assert_allclose(actual, expected, rtol=0.0, atol=1e-15)


def test_ttest_preserves_infinite_welch_statistics_and_zeros_nan() -> None:
    """Regression test for F15: zero-variance shifted gene has |t| = +inf and ranks top."""
    ctrl = np.array([[0.0, 1.0, 2.0, 7.0], [0.0, 2.0, 3.0, 7.0], [0.0, 3.0, 4.0, 7.0]])
    true = np.array([[5.0, 2.0, 3.0, 7.0], [5.0, 3.0, 4.0, 7.0], [5.0, 4.0, 5.0, 7.0]])
    # Gene 0: 0 -> 5 with zero variance => |t| = +inf (must rank #1).
    # Gene 3: 7 -> 7 with zero variance => 0/0 = NaN => score 0 (must rank last).
    selected = select_de_genes(ctrl, true, top_k=2, method="ttest")
    assert int(selected[0]) == 0
    assert 3 not in selected.tolist()


def test_pds_cancels_shared_ctrl_and_rejects_non_finite_overflow() -> None:
    """Regression test for F16: cancel 1-D ctrl and fail closed on L1 overflow."""
    # Subtracting ctrl directly would overflow 1e307 - (-1.75e308) -> inf,
    # whereas algebraic cancellation yields finite L1 distances and exact chance PDS.
    true_ok = np.array([[1e307, 1e307], [0.0, 0.0]], dtype=np.float64)
    pred_ok = np.array([[1e307, 1e307], [1e307, 1e307]], dtype=np.float64)
    ctrl_extreme = np.array([-1.75e308, -1.75e308], dtype=np.float64)
    assert pds(true_ok, pred_ok, ctrl=ctrl_extreme) == pytest.approx(0.5)

    # Genuine L1 distance overflow raises ValueError in both constant and pairwise paths.
    true_ovf = np.array([[1e308, 1e308], [-1e308, -1e308]], dtype=np.float64)
    pred_const = np.array([[1e308, 1e308], [1e308, 1e308]], dtype=np.float64)
    with pytest.raises(ValueError, match="overflowed to non-finite"):
        pds(true_ovf, pred_const, ctrl=np.array([-1e308, -1e308]))

    pred_pair = np.array([[1e308, 1e308], [0.0, 0.0]], dtype=np.float64)
    with pytest.raises(ValueError, match="overflowed to non-finite"):
        pds(true_ovf, pred_pair)

    with pytest.raises(ValueError, match="overflowed to non-finite"):
        delta_pearson_topk([0.0, -1e308], [1.0, 1e308], [1.0, 1e308], [0, 1])

    with pytest.raises(ValueError, match="overflowed to a non-finite"):
        improvement_over_baseline(1e308, 1e-308)


def test_constant_predicted_row_scores_zero_in_aggregate_evaluation() -> None:
    """Regression test: a constant predicted row (e.g., all zeros) must score 0.0
    on both p_delta_top20 and all_gene_pearson in aggregate evaluation, while
    standalone all_gene_pearson still raises by default."""
    ctrl = np.array([1.0, 2.0, 3.0, 4.0])
    true = np.array(
        [
            [2.0, 2.0, 1.0, 5.0],
            [0.5, 4.0, 3.0, 2.0],
        ]
    )
    de_idx = [[0, 2, 3], [1, 3, 0]]
    pred_with_zero_row = np.array(
        [
            [0.0, 0.0, 0.0, 0.0],
            [0.5, 4.0, 3.0, 2.0],
        ]
    )

    with pytest.raises(ValueError, match="constant vector"):
        all_gene_pearson(true[0], pred_with_zero_row[0])
    assert all_gene_pearson(true[0], pred_with_zero_row[0], on_constant="zero") == 0.0
    with pytest.raises(ValueError, match="constant vector"):
        all_gene_pearson([5.0, 5.0, 5.0], [1.0, 2.0, 3.0], on_constant="zero")

    agg = evaluate_profile_predictions(ctrl, true, pred_with_zero_row, de_idx)
    # Row 0 has constant pred (all_gene_pearson = 0.0) while pred - ctrl = -ctrl is non-constant;
    # row 1 is an exact match (1.0 on both).
    row0_delta = delta_pearson_topk(ctrl, true[0], pred_with_zero_row[0], de_idx[0])
    assert agg.p_delta_top20 == pytest.approx(0.5 * (row0_delta + 1.0))
    assert agg.all_gene_pearson == pytest.approx(0.5)
