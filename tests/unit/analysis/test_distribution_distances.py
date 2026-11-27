import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("numba")
from scipy import stats  # noqa: E402 - optional dependency guards must run first
from sklearn.linear_model import LogisticRegression  # noqa: E402 - optional dependency guards must run first
from sklearn.metrics.pairwise import linear_kernel, polynomial_kernel, rbf_kernel  # noqa: E402 - optional dependency guards must run first

from alphadiana.analysis.group_distances import GroupDistance  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def cells():
    rng = np.random.default_rng(47)
    labels = np.repeat(["a", "b", "c"], [18, 23, 22])
    matrix = rng.negative_binomial(1, 0.2, size=(len(labels), 9))
    obs = pd.DataFrame({"group": labels}, index=[str(i) for i in range(len(labels))])
    return ad.AnnData(matrix, obs=obs, obsm={"X_pca": matrix.astype(np.float32)})


@pytest.mark.parametrize("name", ["linear", "rbf", "poly"])
def test_mmd_direct_group_and_bootstrap(cells, name):
    left = cells.X[:18]
    right = cells.X[18:41]
    distance = GroupDistance("mmd")
    options = {"kernel": name, "gamma": 0.013, "degree": 2}
    kernels = {
        "linear": lambda x, y: linear_kernel(x, y),
        "rbf": lambda x, y: rbf_kernel(x, y, gamma=0.013),
        "poly": lambda x, y: polynomial_kernel(x, y, gamma=0.013, coef0=0, degree=2),
    }
    kernel = kernels[name]
    expected = (
        kernel(left, left).mean()
        + kernel(right, right).mean()
        - 2 * kernel(left, right).mean()
    )
    assert distance(left, right, **options) == pytest.approx(expected)
    assert distance.pairwise(cells, groupby="group", **options).loc[
        "a", "b"
    ] == pytest.approx(expected)
    assert distance.onesided_distances(
        cells, groupby="group", selected_group="b", **options
    ).loc["a"] == pytest.approx(expected)
    means, variance = distance.pairwise(
        cells,
        groupby="group",
        groups=["a", "b"],
        bootstrap=True,
        n_bootstrap=5,
        random_state=8,
        **options,
    )
    scalar = distance.bootstrap(left, right, n_bootstrap=5, random_state=8, **options)
    assert means.loc["a", "b"] == pytest.approx(scalar.mean)
    assert variance.loc["a", "b"] == pytest.approx(scalar.variance)
    assert not len(cells.obsp)


def test_featurewise_ks_and_tie_behavior(cells):
    left = cells.X[:18]
    right = cells.X[18:41]
    expected = np.mean(
        [stats.ks_2samp(x, y).statistic for x, y in zip(left.T, right.T, strict=True)]
    )
    assert GroupDistance("ks_test")(left, right) == pytest.approx(expected)


def test_nbll_rejects_invalid_counts(cells):
    matrix = cells.X
    distance = GroupDistance("nb_ll")
    with pytest.raises(ValueError, match="raw counts"):
        distance(matrix, matrix - 10)
    with pytest.raises(ValueError, match="raw counts"):
        distance(matrix, matrix + 0.1)


def test_classifier_projection_uses_all_training_groups_and_expression(cells):
    selected = cells.obs["group"] == "b"
    fit = LogisticRegression().fit(
        cells.X[~selected], cells.obs.loc[~selected, "group"]
    )
    expected = 1 - fit.predict_proba(cells.X[selected])[:, 0].mean()
    distance = GroupDistance("classifier_cp", obsm_key="missing_embedding")
    scores = distance.onesided_distances(
        cells, groupby="group", selected_group="b", groups=["b", "a"]
    )
    assert scores.index.to_list() == ["b", "a"]
    assert scores.loc["a"] == pytest.approx(expected)
    assert scores.loc["b"] == 0
    with pytest.raises(NotImplementedError):
        distance.pairwise(cells, groupby="group")
    with pytest.raises(NotImplementedError):
        distance.onesided_distances(
            cells, groupby="group", selected_group="b", bootstrap=True
        )


def test_mean_variance_bootstrap_preserves_csc_reduction_order(cells):
    from scipy.sparse import csc_matrix

    rng = np.random.default_rng(368)
    cells.layers["expression"] = csc_matrix(rng.lognormal(size=cells.shape).astype(np.float32))
    left, right = cells.layers["expression"][:18], cells.layers["expression"][18:41]
    distance = GroupDistance("mean_var_distribution", layer_key="expression")
    rng = np.random.default_rng(11)
    indices = [
        (rng.choice(18, 18, replace=True), rng.choice(23, 23, replace=True))
        for _ in range(3)
    ]
    expected = [distance(left[x].toarray(), right[y].toarray()) for x, y in indices]
    assert distance.bootstrap(left, right, n_bootstrap=3, random_state=11).mean == np.mean(expected)
    means, _ = distance.pairwise(
        cells, groupby="group", groups=["a", "b"], bootstrap=True, n_bootstrap=3, random_state=11,
    )
    expected_pairwise = [distance(left.toarray()[x], right[y].toarray()) for x, y in indices]
    assert means.loc["a", "b"] == np.mean(expected_pairwise)


def test_mmd_same_float64_matrix_uses_within_kernel_reduction():
    values = np.random.default_rng(13).normal(size=(112, 20)) * 1e3
    assert GroupDistance("mmd")(values, values, kernel="poly") == 0


def test_bootstrap_validates_full_group_before_resampling(cells):
    values = cells.obsm["X_pca"].copy()
    values[0, 0] = np.nan
    cells.obsm["X_pca"] = values
    with pytest.raises(ValueError, match="non-finite"):
        GroupDistance("euclidean").onesided_distances(
            cells, groupby="group", groups=["a", "b"], selected_group="b",
            bootstrap=True, n_bootstrap=1, random_state=4,
        )


@pytest.mark.parametrize("onesided", [False, True])
def test_cached_distances_reject_unused_metric_options(cells, onesided):
    distance = GroupDistance("mean_pairwise")
    with pytest.raises(TypeError, match="Use cell_wise_metric"):
        if onesided:
            distance.onesided_distances(cells, groupby="group", selected_group="b", metric="cityblock")
        else:
            distance.pairwise(cells, groupby="group", metric="cityblock")
    assert not len(cells.obsp)
