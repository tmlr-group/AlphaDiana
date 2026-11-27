import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("ott")

from alphadiana.analysis.group_distances import GroupDistance  # noqa: E402 - optional dependency guards must run first


def test_wasserstein_regularized_cost_and_group_axis():
    left = np.arange(10).reshape(5, 2)
    right = np.arange(10, 22).reshape(6, 2)
    labels = pd.DataFrame(
        {"group": ["left"] * 5 + ["right"] * 6}, index=list("abcdefghijk")
    )
    data = ad.AnnData(
        np.vstack((left, right)), obs=labels, obsm={"X_pca": np.vstack((left, right))}
    )
    distance = GroupDistance("wasserstein")
    # Fixed pertpy with JAX's default float32 backend.
    expected = 254.00790405273438
    assert distance(left, right) == pytest.approx(expected, rel=2e-6)
    pairwise = distance.pairwise(data, groupby="group")
    assert pairwise.loc["left", "right"] == pytest.approx(expected, rel=2e-6)
    assert pairwise.loc["right", "right"] == 0
    one_sided = distance.onesided_distances(
        data, groupby="group", selected_group="right"
    )
    assert one_sided.index.to_list() == ["left", "right"]
    assert one_sided["left"] == pytest.approx(expected, rel=2e-6)
    estimate = distance.bootstrap(left, right, n_bootstrap=2, random_state=18)
    assert np.isfinite(estimate).all()
