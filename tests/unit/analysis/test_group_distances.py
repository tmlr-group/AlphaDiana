from functools import partial

import pytest

ad = pytest.importorskip("anndata")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
sklearn = pytest.importorskip("sklearn.metrics")
sparse = pytest.importorskip("scipy.sparse")


@pytest.fixture
def cells():
    coords = np.array([
        [0, 1, 4], [0, 3, 1], [3, 1, 4], [1, 7, 3],
        [0, 5, 2], [2, 5, 7], [5, 3, 2], [4, 3, 3],
    ], dtype=np.float32)
    groups = pd.Categorical(["b", "a"] * 4, categories=["a", "b", "unused"], ordered=True)
    obs = pd.DataFrame({"sample": groups}, index=[f"c{i}" for i in range(len(coords))])
    return ad.AnnData(coords, obs=obs, obsm={"X_pca": coords}, layers={"counts": sparse.csr_matrix(coords)})


def test_pairwise_and_one_sided_r2_keep_direction_and_order(cells):
    from alphadiana.analysis.group_distances import GroupDistance

    metric = GroupDistance("r2_distance", layer_key="counts")
    left, right = cells.X[::2], cells.X[1::2]
    b_to_a = 1 - sklearn.r2_score(left.mean(0), right.mean(0))
    a_to_b = 1 - sklearn.r2_score(right.mean(0), left.mean(0))
    assert b_to_a != a_to_b
    paired = metric.pairwise(cells, groupby="sample")
    assert paired.name == "pairwise r2_distance"
    assert paired.index.equals(pd.Index(cells.obs["sample"].unique(), name="sample"))
    np.testing.assert_array_equal(paired.to_numpy(), [[0, b_to_a], [b_to_a, 0]])
    single = metric.onesided_distances(cells, groupby="sample", groups=["a"], selected_group="b")
    assert single.index.to_list() == ["a"]
    assert single.name == "r2_distance to b"
    assert single.loc["a"] == a_to_b


def test_bootstrap_self_distance_and_population_variance(cells):
    from alphadiana.analysis.group_distances import GroupDistance

    metric = GroupDistance("mean_absolute_error")
    left = cells.X[::2]
    rng = np.random.default_rng(31)
    expected = []
    for _ in range(8):
        a = left[rng.choice(4, 4)]
        b = left[rng.choice(4, 4)]
        expected.append(np.abs(a.mean(0) - b.mean(0)).sum() / 3)
    options = {"n_bootstrap": 8, "random_state": 31}
    scalar = metric.bootstrap(left, left, **options)
    assert scalar.mean == pytest.approx(np.mean(expected))
    assert scalar.variance == pytest.approx(np.var(expected))
    matrix, variance = metric.pairwise(cells, groupby="sample", bootstrap=True, **options)
    single, single_variance = metric.onesided_distances(
        cells, groupby="sample", selected_group="b", bootstrap=True, **options,
    )
    assert matrix.loc["b", "b"] == single.loc["b"] == scalar.mean
    assert variance.loc["b", "b"] == single_variance.loc["b"] == scalar.variance


def test_profile_location_and_feature_errors(cells):
    from alphadiana.analysis.group_distances import GroupDistance

    with pytest.raises(ValueError, match="either an obsm_key or a layer_key"):
        GroupDistance("euclidean", obsm_key="X_pca", layer_key="counts")
    with pytest.raises(ValueError, match="same feature count"):
        GroupDistance("euclidean")(cells.X, cells.X[:, :-1])
    with pytest.raises(ValueError, match="absent"):
        GroupDistance().onesided_distances(cells, groupby="sample", selected_group="unused")


def test_integer_labels_and_float32_bootstrap(cells):
    from alphadiana.analysis.group_distances import GroupDistance

    cells.obs["sample"] = [4, 1] * 4
    metric = GroupDistance("mse")
    assert metric.pairwise(cells, groupby="sample").index.tolist() == [4, 1]
    values = np.random.default_rng(1).normal(size=(116, 17)).astype(np.float32) * 1000
    result = metric.bootstrap(values[::2], values[1::2])
    # Allow the observed one-ULP baseline difference; reject promoted accumulation.
    assert result.variance == float(np.float32(result.variance))
    np.testing.assert_array_max_ulp(
        result.variance, 541204352.0, maxulp=1, dtype=np.float32,
    )


@pytest.mark.parametrize("name", ["mse", "mean_absolute_error"])
def test_custom_aggregation_normalizes_by_input_feature_count(name):
    from alphadiana.analysis.group_distances import GroupDistance

    left = np.array([[0, 1, 2], [4, 5, 6]], dtype=np.float32)
    right = np.array([[1, 4, 5], [1, 2, 3]], dtype=np.float32)
    assert GroupDistance(name, agg_fct=partial(np.mean, keepdims=True))(left, right) == pytest.approx(1 / 3)


def test_energy_layer_selection_preserves_input(cells):
    from alphadiana.analysis.energy_distance import pairwise_energy_distance

    dense = pairwise_energy_distance(cells, groupby="sample")
    sparse_result = pairwise_energy_distance(cells, groupby="sample", layer_key="counts")
    pd.testing.assert_frame_equal(dense, sparse_result)
    assert not cells.obsp
