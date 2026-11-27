import numpy as np
import pandas as pd
import pytest

ad = pytest.importorskip("anndata")
pytest.importorskip("scanpy")

from alphadiana.analysis.dose_response import (  # noqa: E402 - optional dependency guards must run first
    dose_response,
    fit_dose_response,
    plot_dose_response,
)


def test_measured_distance_uses_embedding_and_mean_expression_uses_selected_layer():
    obs = pd.DataFrame(
        {
            "perturbation": ["control", "sample", "sample", "sample"],
            "dose": [0, 10, 2, 2],
            "cohort": ["a", "b", "b", "b"],
        },
        index=["c0", "c1", "c2", "c3"],
    )
    data = ad.AnnData(np.array([[10.0], [20.0], [4.0], [12.0]]), obs=obs)
    data.obsm["position"] = np.array([[1.0], [8.0], [2.0], [4.0]])
    data.layers["counts"] = data.X * 2
    result = dose_response(data, metric="euclidean", embedding_key="position")

    assert result.obs_names.tolist() == ["sample_2", "sample_10"]
    assert result.obs["dose"].tolist() == [2, 10]
    assert result.obs["cohort"].tolist() == ["b", "b"]
    np.testing.assert_array_equal(result.obs["distance"], [2, 7])
    np.testing.assert_array_equal(result.X[:, 0], [8, 20])
    with pytest.raises(ValueError, match="reserved"):
        dose_response(data, dose_col="distance", embedding_key="position")
    counts = dose_response(data, metric="euclidean", layer_key="counts")
    np.testing.assert_array_equal(counts.X[:, 0], [16, 40])


def test_hill_fits_preserve_row_order_and_mark_unfit_groups():
    doses = np.array([0, 1, 3, 10, 30, 100])
    data = ad.AnnData(
        obs=pd.DataFrame(
            {
                "perturbation": ["drug", "constant"] * len(doses),
                "dose": np.repeat(doses, 2),
                "response": np.column_stack(
                    (doses / (10 + doses), np.full(len(doses), 2))
                ).ravel(),
            },
            index=[f"well{i}" for i in range(2 * len(doses))],
        )
    )
    with pytest.warns(UserWarning, match="constant"):
        fit_dose_response(data, "response")
    assert data.obs["response_ec50"].iloc[::2].to_numpy() == pytest.approx(10)
    assert data.obs["response_fitted"].iloc[::2].to_numpy() == pytest.approx(
        doses / (10 + doses), abs=1e-8
    )
    assert data.obs["response_fitted"].iloc[1::2].isna().all()
    assert data.obs["response_ec50_in_range"].tolist() == [True, False] * len(doses)

    figure = plot_dose_response(data, "response")
    assert [axis.get_title() for axis in figure.axes] == ["drug", "constant"]
    np.testing.assert_array_equal(
        figure.axes[0].collections[0].get_offsets()[:, 0], doses
    )
    assert len(figure.axes[0].lines) == 2
    assert not figure.axes[1].lines


def test_measurement_allows_labeled_doses_and_unlabeled_controls():
    data = ad.AnnData(
        X=np.array([[1.0], [4.0], [10.0]]),
        obs=pd.DataFrame(
            {
                "perturbation": ["control", "test", "test"],
                "dose": [None, "low", "high"],
            },
            index=["c0", "c1", "c2"],
        ),
    )
    data.obsm["X_pca"] = data.X.copy()
    result = dose_response(data, metric="euclidean")
    assert result.obs["dose"].tolist() == ["high", "low"]
    assert result.obs["distance"].tolist() == [9.0, 3.0]


def test_missing_fit_label_does_not_change_usable_curves():
    doses = np.array([0, 1, 3, 10, 30, 100, 1])
    data = ad.AnnData(
        obs=pd.DataFrame(
            {
                "perturbation": ["drug"] * 6 + [None],
                "dose": doses,
                "response": doses / (10 + doses),
            },
            index=[f"well{i}" for i in range(len(doses))],
        )
    )
    with pytest.warns(UserWarning, match="without a target label"):
        fit_dose_response(data, "response")
    assert data.obs["response_ec50"].iloc[:6].to_numpy() == pytest.approx(10)
    assert pd.isna(data.obs["response_fitted"].iloc[-1])
    assert not data.obs["response_ec50_in_range"].iloc[-1]
    fig = plot_dose_response(data, "response")
    assert [ax.get_title() for ax in fig.axes] == ["drug"]


def test_zero_only_doses_draw_a_measured_point_without_a_curve():
    data = ad.AnnData(
        obs=pd.DataFrame(
            {"perturbation": ["drug"], "dose": [0], "distance": [0.2]},
            index=["well0"],
        )
    )
    ax = plot_dose_response(data).axes[0]
    np.testing.assert_array_equal(ax.collections[0].get_offsets(), [[0.0, 0.2]])
    assert ax.get_xscale() == "linear"
    assert not ax.lines


def test_group_labels_that_flatten_to_the_same_name_keep_distinct_ordered_rows():
    data = ad.AnnData(
        X=np.array([[0.0], [4.0], [10.0]]),
        obs=pd.DataFrame(
            {
                "perturbation": ["control", "a_b", "a"],
                "dose": ["0", "c", "b_c"],
                "n_obs_aggregated": [100, 100, 100],
            },
            index=["c0", "c1", "c2"],
        ),
    )
    data.obsm["X_pca"] = data.X.copy()
    result = dose_response(data, metric="euclidean")
    assert result.obs_names.is_unique
    assert result.obs["perturbation"].tolist() == ["a", "a_b"]
    assert result.obs["distance"].tolist() == [10.0, 4.0]
    assert result.obs["n_obs_aggregated"].tolist() == [1, 1]
