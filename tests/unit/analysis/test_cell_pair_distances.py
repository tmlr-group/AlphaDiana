import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")

ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
spatial = pytest.importorskip("scipy.spatial.distance")
pytest.importorskip("sklearn")
pytest.importorskip("numba")

from alphadiana.analysis.energy_distance import pairwise_energy_distance  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.group_distances import GroupDistance  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def cells():
    groups = ["B", "A", "B", "C", "A", "B", "C", "C", "A", "A", "B"]
    values = np.random.default_rng(31).normal(size=(len(groups), 4))
    obs = pd.DataFrame(
        {"group": pd.Categorical(groups)}, index=[str(i) for i in range(len(groups))]
    )
    data = ad.AnnData(sparse.csr_matrix(values), obs=obs)
    data.layers["x2"] = sparse.csr_matrix(2 * values)
    data.layers["x3"] = sparse.csr_matrix(3 * values)
    data.obsm["X_pca"] = values
    return data


def test_energy_group_path_matches_the_existing_euclidean_distance(cells):
    energy = GroupDistance("edistance")
    expected = pairwise_energy_distance(cells, groupby="group", groups=["C", "A", "B"])
    actual = energy.pairwise(cells, groupby="group", groups=["C", "A", "B"])
    pd.testing.assert_frame_equal(
        actual, expected, check_exact=False, rtol=1e-13, atol=1e-13
    )
    one = energy.onesided_distances(
        cells, groupby="group", groups=["B", "C"], selected_group="A"
    )
    np.testing.assert_allclose(
        one, expected.loc[["B", "C"], "A"], rtol=1e-13, atol=1e-13
    )
    layer = GroupDistance("edistance", layer_key="x2")
    np.testing.assert_allclose(
        layer.pairwise(cells, groupby="group", groups=["C", "A", "B"]), 2 * actual
    )
    assert not len(cells.obsp)


@pytest.mark.parametrize("metric", ["edistance", "mean_pairwise"])
def test_precomputed_group_bootstrap_matches_seeded_partition(metric, cells):
    distance = GroupDistance(metric, cell_wise_metric="cityblock")
    distance.precompute_distances(cells, n_jobs=1)
    cached = cells.obsp[distance.precomputed_key]
    raw = cells.obsm["X_pca"]
    np.testing.assert_allclose(cached, spatial.cdist(raw, raw, "cityblock"))
    indices = cells.obs.groupby("group", observed=True).indices
    rng = np.random.default_rng(81)
    expected = []
    for _ in range(17):
        left = rng.choice(indices["C"], len(indices["C"]), replace=True)
        right = rng.choice(indices["B"], len(indices["B"]), replace=True)
        between = cached[np.ix_(left, right)].mean()
        expected.append(
            between
            if metric == "mean_pairwise"
            else 2 * between
            - cached[np.ix_(left, left)].mean()
            - cached[np.ix_(right, right)].mean()
        )
    options = {"bootstrap": True, "n_bootstrap": 17, "random_state": 81}
    means, variances = distance.pairwise(
        cells, groupby="group", groups=["C", "B"], **options
    )
    one, one_var = distance.onesided_distances(
        cells, groupby="group", groups=["C", "B"], selected_group="B", **options
    )
    assert means.loc["C", "B"] == pytest.approx(np.mean(expected))
    assert variances.loc["C", "B"] == pytest.approx(np.var(expected))
    np.testing.assert_equal(np.diag(means), [0, 0])
    np.testing.assert_equal(np.diag(variances), [0, 0])
    np.testing.assert_allclose(one, [np.mean(expected), 0])
    np.testing.assert_allclose(one_var, [np.var(expected), 0])
    assert cells.obsp[distance.precomputed_key] is cached


def test_mean_pairwise_keeps_distinct_layer_caches(cells):
    first = GroupDistance("mean_pairwise", layer_key="x2")
    second = GroupDistance("mean_pairwise", layer_key="x3")
    two = first.pairwise(cells, groupby="group", n_jobs=1)
    three = second.pairwise(cells, groupby="group", n_jobs=1)
    np.testing.assert_allclose(three, 1.5 * two)
    assert set(cells.obsp) == {first.precomputed_key, second.precomputed_key}


def test_embedding_and_layer_caches_remain_distinct(cells):
    cells.obsm["layer_x2"] = cells.layers["x3"].toarray()
    layer = GroupDistance("mean_pairwise", layer_key="x2")
    embedding = GroupDistance("mean_pairwise", obsm_key="layer_x2")
    layer_distances = layer.pairwise(cells, groupby="group", n_jobs=1)
    embedding_distances = embedding.pairwise(cells, groupby="group", n_jobs=1)
    np.testing.assert_allclose(embedding_distances, 1.5 * layer_distances)
    assert set(cells.obsp) == {layer.precomputed_key, embedding.precomputed_key}


@pytest.mark.parametrize("method", ["pairwise", "onesided_distances"])
def test_invalid_bootstrap_count_raises_before_allocating_cache(cells, method):
    distance = GroupDistance("edistance")
    options = {"selected_group": "A"} if method == "onesided_distances" else {}
    with pytest.raises(ValueError, match="n_bootstrap must be positive"):
        getattr(distance, method)(
            cells,
            groupby="group",
            groups=["A"],
            bootstrap=True,
            n_bootstrap=0,
            **options,
        )
    assert not len(cells.obsp)


def test_direct_mean_pairwise_accepts_metric_options(cells):
    values = cells.obsm["X_pca"]
    baseline = values[::2]
    comparison = values[1::2]
    distance = GroupDistance("mean_pairwise")
    assert distance(baseline, comparison, metric="minkowski", p=3) == pytest.approx(
        spatial.cdist(baseline, comparison, "minkowski", p=3).mean()
    )
    rng = np.random.default_rng(5)
    expected = [
        spatial.cdist(
            baseline[rng.choice(len(baseline), len(baseline))],
            comparison[rng.choice(len(comparison), len(comparison))],
            "minkowski",
            p=3,
        ).mean()
        for _ in range(11)
    ]
    assert distance.bootstrap(
        baseline, comparison, metric="minkowski", p=3, n_bootstrap=11, random_state=5
    ) == pytest.approx((np.mean(expected), np.var(expected)))


def test_cached_energy_bootstrap_uses_float64_accumulation(cells):
    cells.obsm["X_pca"] = cells.obsm["X_pca"].astype(np.float32)
    energy = GroupDistance("edistance")
    energy.precompute_distances(cells, n_jobs=1)
    cache = cells.obsp[energy.precomputed_key]
    assert cache.dtype == np.float32
    indices = cells.obs.groupby("group", observed=True).indices
    rng = np.random.default_rng(5)
    reference = []
    for _ in range(13):
        left = rng.choice(indices["A"], len(indices["A"]))
        right = rng.choice(indices["C"], len(indices["C"]))
        reference.append(
            2 * cache[np.ix_(left, right)].mean(dtype=np.float64)
            - cache[np.ix_(left, left)].mean(dtype=np.float64)
            - cache[np.ix_(right, right)].mean(dtype=np.float64)
        )
    means, variances = energy.pairwise(
        cells,
        groupby="group",
        groups=["A", "C"],
        bootstrap=True,
        n_bootstrap=13,
        random_state=5,
    )
    np.testing.assert_allclose(
        means.loc["A", "C"], np.mean(reference), rtol=0, atol=1e-14
    )
    np.testing.assert_allclose(
        variances.loc["A", "C"], np.var(reference), rtol=0, atol=1e-14
    )
