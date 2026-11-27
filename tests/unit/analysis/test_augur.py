import random

import numpy as np
import pytest

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")
sc = pytest.importorskip("scanpy")
pytest.importorskip("skmisc.loess")
pytest.importorskip("rich")
pytest.importorskip("statsmodels")

from alphadiana.analysis.augur import Augur  # noqa: E402 - optional dependency guards must run first


def test_seed_reproduces_fold_scores_and_observation_alignment():
    rng = np.random.default_rng(912)
    counts = rng.poisson(2.0, size=(80, 16))
    counts[20:40, :3] += 6
    counts[60:, :3] += 4
    cells = ad.AnnData(
        X=counts,
        obs=pd.DataFrame(
            {
                "lineage": ["a"] * 40 + ["b"] * 40,
                "condition": ["control"] * 20
                + ["treated"] * 20
                + ["control"] * 20
                + ["treated"] * 20,
            },
            index=[f"cell-{i}" for i in range(80)],
        ),
    )
    augur = Augur("random_forest_classifier", n_estimators=8)

    def run():
        loaded = augur.load(cells, cell_type_col="lineage", label_col="condition")
        return augur.predict(
            loaded,
            n_subsamples=2,
            subsample_size=12,
            feature_perc=0.75,
            n_threads=1,
            random_state=19,
            augur_mode="velocity",
        )

    random_state = random.getstate()
    annotated, first = run()
    _, second = run()
    assert random.getstate() == random_state
    assert annotated.obs_names.tolist() == cells.obs_names.tolist()
    assert annotated.obs["augur_score"].notna().all()
    assert set(first["summary_metrics"]) == {"a", "b"}
    assert len(first["full_results"]) == 12
    assert (
        first["summary_metrics"]
        .loc[["mean_precision", "mean_f1", "mean_recall"]]
        .notna()
        .all()
        .all()
    )
    pd.testing.assert_frame_equal(
        first["full_results"], second["full_results"], check_exact=True
    )
    pd.testing.assert_frame_equal(
        first["feature_importances"], second["feature_importances"], check_exact=True
    )

    single_condition = cells[:20].copy()
    single_condition.obs_names = [f"single-{i}" for i in range(20)]
    single_condition.obs["lineage"] = "single"
    prepared = augur.load(
        ad.concat([cells, single_condition]),
        cell_type_col="lineage",
        label_col="condition",
    )
    annotated, results = augur.predict(
        prepared,
        n_subsamples=2,
        subsample_size=12,
        n_threads=1,
        random_state=19,
        augur_mode="velocity",
    )
    assert set(results["summary_metrics"]) == {"a", "b"}
    assert annotated.obs.loc[single_condition.obs_names, "augur_score"].isna().all()


def test_load_uses_selected_layer_and_filters_plain_text_labels():
    cells = ad.AnnData(
        X=np.array([[0, 1], [3, 0], [1, 7]]),
        obs=pd.DataFrame(
            {"group": ["second", "other", "first"], "type": ["a", "a", "a"]},
            index=["s", "o", "f"],
        ),
        layers={"counts": np.array([[4, 1], [3, 6], [2, 7]], dtype=float)},
    )
    model = Augur("random_forest_classifier", max_features="auto")
    prepared = model.load(
        cells,
        layer="counts",
        label_col="group",
        cell_type_col="type",
        condition_label="first",
        treatment_label="second",
    )

    assert prepared.obs_names.tolist() == ["f", "s"]
    assert prepared.obs["y_"].tolist() == [0, 1]
    np.testing.assert_array_equal(prepared.X, [[2, 7], [4, 1]])
    np.testing.assert_array_equal(cells.X, [[0, 1], [3, 0], [1, 7]])
    assert model.estimator.max_features == 1.0

    prepared = model.load(
        cells, layer="counts", label_col="group", cell_type_col="type"
    )
    sc.pp.log1p(prepared)
    np.testing.assert_array_equal(cells.layers["counts"], [[4, 1], [3, 6], [2, 7]])
    np.testing.assert_array_equal(prepared.layers["counts"], cells.layers["counts"])

    cells.obs.loc["o", "group"] = None
    with pytest.raises(ValueError, match="contains missing labels"):
        model.load(cells, label_col="group", cell_type_col="type")
    selected = model.load(
        cells,
        label_col="group",
        cell_type_col="type",
        condition_label="first",
        treatment_label="second",
    )
    assert selected.obs_names.tolist() == ["f", "s"]


def test_small_panel_hvg_route_and_signed_variance_fit():
    rng = np.random.default_rng(313)
    model = Augur("random_forest_classifier")
    counts = ad.AnnData(rng.poisson(3.0, size=(40, 1001)))
    selected = model.select_highly_variable(counts)
    assert selected.var["highly_variable"].all()

    signed = ad.AnnData(rng.normal(loc=-0.6, size=(40, 1020)))
    selected = model.select_variance(
        signed, var_quantile=0.5, filter_negative_residuals=False
    )
    assert selected.var["highly_variable"].sum() == 499
