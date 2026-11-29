import numpy as np
import pytest

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")
sparse = pytest.importorskip("scipy.sparse")
stats = pytest.importorskip("scipy.stats")
plt = pytest.importorskip("matplotlib.pyplot")
pytest.importorskip("seaborn")

from alphadiana.analysis.expression_predictions import (  # noqa: E402 - optional dependency guards must run first
    evaluate_expression_predictions,
    expression_regression,
    plot_expression_prediction_scores,
    plot_expression_regression,
)


@pytest.fixture
def cells():
    rng = np.random.default_rng(42)
    rows = []
    matrices = []
    for cell_type in ["ct2", "ct1"]:
        for condition, mean in [("ctrl", 1), ("stim", 4), ("pred_b", 3), ("pred_a", 4)]:
            matrices.append(rng.poisson(mean, size=(8, 5)).astype(float))
            rows.extend([(cell_type, condition)] * 8)
    obs = pd.DataFrame(rows, columns=["type", "condition"], index=[f"c{i}" for i in range(len(rows))])
    var = pd.DataFrame(index=[f"g{i}" for i in range(5)])
    return ad.AnnData(sparse.csr_matrix(np.vstack(matrices)), obs=obs, var=var)


def test_scores_follow_cell_type_and_prediction_order(cells):
    results = evaluate_expression_predictions(
        cells, cell_type_key="type", condition_key="condition",
        control="ctrl", perturbed="stim", predictions=["pred_a", "pred_b"],
    )
    assert results[["cell_type", "predicted"]].to_records(index=False).tolist() == [
        ("ct2", "pred_a"), ("ct2", "pred_b"), ("ct1", "pred_a"), ("ct1", "pred_b")
    ]
    assert np.isfinite(results.iloc[:, 2:]).all(axis=None)
    figure = plot_expression_prediction_scores(results, metric="scaled_energy_distance")
    plt.close(figure)


def test_regression_keeps_feature_order_and_selected_score(cells):
    profiles, scores = expression_regression(
        cells, condition_key="condition", predicted="pred_a", observed="stim",
        selected_genes=["g4", "g0", "g2"],
    )
    assert profiles.index.equals(cells.var_names)
    assert profiles.columns.tolist() == ["pred_a", "stim"]
    np.testing.assert_array_equal(
        profiles["pred_a"], np.asarray(cells[cells.obs["condition"] == "pred_a"].X.mean(axis=0)).ravel()
    )
    np.testing.assert_equal(scores["selected_genes"], stats.linregress(*profiles.loc[["g4", "g0", "g2"]].to_numpy().T).rvalue**2)
    figure = plot_expression_regression(profiles, scores)
    np.testing.assert_array_equal(figure.axes[0].collections[0].get_offsets(), profiles.to_numpy())
    plt.close(figure)


def test_same_controls_and_missing_plot_gene_raise(cells):
    with pytest.raises(ValueError, match="distinct"):
        evaluate_expression_predictions(
            cells, cell_type_key="type", condition_key="condition",
            control="ctrl", perturbed="ctrl", predictions=["pred_a"],
        )
    profiles, scores = expression_regression(
        cells, condition_key="condition", predicted="pred_a", observed="stim"
    )
    before = plt.get_fignums()
    with pytest.raises(KeyError, match="missing"):
        plot_expression_regression(profiles, scores, highlighted_genes=["missing"])
    assert plt.get_fignums() == before


def test_variance_overlay_keeps_regression_scores(cells):
    pytest.importorskip("fast_array_utils")
    options = {"condition_key": "condition", "predicted": "pred_a", "observed": "stim", "statistic": "variance"}
    profiles, scores = expression_regression(cells, **options, comparison="ctrl")
    _, baseline = expression_regression(cells, **options)
    pd.testing.assert_series_equal(scores, baseline)
    figure = plot_expression_regression(profiles, scores, highlighted_genes=["g2"])
    ax = figure.axes[0]
    np.testing.assert_array_equal(ax.collections[-1].get_offsets(), profiles[["pred_a", "ctrl"]].to_numpy())
    assert [label.get_text() for label in ax.get_legend().get_texts()] == ["pred_a-ctrl"]
    assert ax.texts[0].get_text() == "g2"
    assert ax.texts[0].get_position() == tuple(profiles.loc["g2", ["pred_a", "stim"]])
    plt.close(figure)
