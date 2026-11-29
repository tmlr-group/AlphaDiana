import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
numba = pytest.importorskip("numba")
pytest.importorskip("sklearn")
pytest.importorskip("statsmodels")


@pytest.fixture(autouse=True)
def single_numba_thread():
    previous = numba.get_num_threads()
    numba.set_num_threads(1)
    try:
        yield
    finally:
        numba.set_num_threads(previous)


@pytest.fixture
def cells():
    return ad.AnnData(
        np.zeros((9, 1)),
        obs=pd.DataFrame(
            {"perturbation": pd.Categorical(["right", "control", "left"] * 3)},
            index=[f"cell-{i}" for i in range(9)],
        ),
        obsm={"X_pca": np.array([[8], [4], [0], [9], [5], [1], [10], [6], [2]], dtype=float)},
    )


@pytest.mark.parametrize("method", ["direct", "precomputed"])
def test_permutation_statistics_preserve_order_and_correction(cells, method):
    from alphadiana.analysis.energy_distance_permutation import (
        permutation_test_energy_distance,
    )

    settings = {"contrast": "control", "method": method, "n_perms": 128, "random_state": 13}
    result = permutation_test_energy_distance(cells, **settings)
    pd.testing.assert_frame_equal(result, permutation_test_energy_distance(cells, **settings))
    pd.testing.assert_index_equal(result.index, pd.Index(cells.obs["perturbation"].unique()))
    np.testing.assert_allclose(result.distance, [56 / 9, 0, 56 / 9])
    np.testing.assert_array_equal(result.pvalue, [1 / 128, 1, 1 / 128])
    np.testing.assert_allclose(result.pvalue_adj, [1 - (1 - 1 / 128) ** 3, 1, 1 - (1 - 1 / 128) ** 3])
    assert result.significant.tolist() == result.significant_adj.tolist() == [True, False, True]
    assert not cells.obsp


@pytest.mark.parametrize("method", ["direct", "precomputed"])
def test_layer_and_embedding_permutation_have_same_results(cells, method):
    from alphadiana.analysis.energy_distance_permutation import (
        permutation_test_energy_distance,
    )

    cells.layers["values"] = cells.obsm["X_pca"]
    options = {"contrast": "control", "method": method, "n_perms": 8, "random_state": 31}
    expected = permutation_test_energy_distance(cells, **options)
    pd.testing.assert_frame_equal(permutation_test_energy_distance(cells, layer_key="values", **options), expected)
    with pytest.raises(ValueError, match="either an obsm_key or a layer_key"):
        permutation_test_energy_distance(cells, obsm_key="X_pca", layer_key="values", **options)


@pytest.mark.parametrize(("method", "dtype"), [("direct", "float32"), ("precomputed", "float64")])
def test_equal_size_permutation_matches_reference_ties(method, dtype):
    from alphadiana.analysis.energy_distance_permutation import (
        permutation_test_energy_distance,
    )

    cells = ad.AnnData(
        np.zeros((8, 1)),
        obs=pd.DataFrame(
            {"perturbation": ["control", "a"] * 4}, index=[f"cell-{i}" for i in range(8)],
        ),
        obsm={"X_pca": np.random.default_rng(0).normal(size=(8, 4)).astype(dtype)},
    )
    result = permutation_test_energy_distance(
        cells, contrast="control", n_perms=150, method=method, random_state=142,
    )
    assert result.loc["a", "pvalue"] == 53 / 150


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"contrast": "missing"}, "absent"),
        ({"n_perms": 0}, "positive"),
        ({"method": "invalid"}, "Unknown"),
    ],
)
def test_invalid_permutation_requests(cells, settings, message):
    from alphadiana.analysis.energy_distance_permutation import (
        permutation_test_energy_distance,
    )

    with pytest.raises(ValueError, match=message):
        permutation_test_energy_distance(cells, **({"contrast": "control"} | settings))
