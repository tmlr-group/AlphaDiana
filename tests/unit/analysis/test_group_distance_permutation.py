import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("statsmodels")
pytest.importorskip("numba")
from sklearn.preprocessing import MinMaxScaler  # noqa: E402 - optional dependency guards must run first

from alphadiana.analysis.group_distance_permutation import (  # noqa: E402 - optional dependency guards must run first
    permutation_test_group_distance,
)
from alphadiana.analysis.group_distances import GroupDistance  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def cells():
    labels = ["b", "reference", "a", "reference", "b", "a", "reference"]
    values = np.random.default_rng(9).normal(size=(len(labels), 4))
    return ad.AnnData(
        values,
        obs=pd.DataFrame({"condition": labels}, index=list("abcdefg")),
        obsm={"X_pca": values},
    )


@pytest.mark.parametrize("metric", ["euclidean", "mean_pairwise"])
def test_permutation_preserves_contrast_rows_and_order(cells, metric):
    opts = {
        "groupby": "condition",
        "contrast": "reference",
        "n_perms": 13,
        "random_state": 829,
    }
    distance = GroupDistance(metric, cell_wise_metric="cityblock")
    result = permutation_test_group_distance(cells, distance=distance, **opts)
    other = permutation_test_group_distance(cells, distance=distance, **opts)
    pd.testing.assert_frame_equal(result, other)
    assert result.index.tolist() == ["b", "reference", "a"]
    assert result.loc["reference"].tolist() == [0.0, 1.0, False, 1.0, False]
    if metric == "mean_pairwise":
        right = cells.X[cells.obs["condition"] == "reference"]
        left = cells.X[cells.obs["condition"] == "b"]
        expected = np.abs(left[:, None] - right).sum(axis=-1).mean()
        assert result.loc["b", "distance"] == pytest.approx(expected)


def test_compare_distance_scaled_uses_original_reference_in_denominator(cells):
    perturbed, predicted, reference = cells.X[:2], cells.X[2:4], cells.X[4:]
    distance = GroupDistance("euclidean")
    scaler = MinMaxScaler().fit(np.vstack((perturbed, reference)))
    expected = distance(
        scaler.transform(perturbed), scaler.transform(predicted)
    ) / distance(reference, scaler.transform(predicted))
    assert (
        distance.compare_distance(
            perturbed, predicted, reference, mode="scaled", fit_to_pert_and_ctrl=True
        )
        == expected
    )


@pytest.mark.parametrize("metric", ["euclidean", "edistance", "mean_pairwise"])
def test_permutation_returns_reference_only_for_single_group(cells, metric):
    reference = cells[cells.obs["condition"] == "reference"].copy()
    result = permutation_test_group_distance(
        reference,
        distance=GroupDistance(metric),
        groupby="condition",
        contrast="reference",
    )
    assert result.index.to_list() == ["reference"]
    assert result.loc["reference"].tolist() == [0.0, 1.0, False, 1.0, False]


@pytest.mark.parametrize(
    "metric", ["euclidean", "root_mean_squared_error", "mse", "mean_absolute_error"]
)
def test_compare_distance_accepts_norm_axis_and_returns_python_float(cells, metric):
    measured = cells.X[:2].astype(np.float32)
    predicted = cells.X[2:4].astype(np.float32)
    reference = cells.X[4:].astype(np.float32)
    distance = GroupDistance(metric)
    score = distance.compare_distance(measured, predicted, reference, axis=0)
    assert type(score) is float
    assert score == distance.compare_distance(measured, predicted, reference)


def test_ks_accepts_infinite_endpoints():
    distance = GroupDistance("ks_test")
    left = np.array([[1.0], [2.0]])
    assert distance(left, np.array([[1.0], [np.inf]])) == 0.5
    assert np.isnan(distance(left, np.array([[1.0], [np.nan]])))
