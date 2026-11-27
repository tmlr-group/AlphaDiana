import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sm = pytest.importorskip("statsmodels.api")
pytest.importorskip("numba")
pytest.importorskip("formulaic_contrasts")
from scipy.sparse import csc_matrix  # noqa: E402 - optional dependency guards must run first

from alphadiana.analysis.expression_statsmodels import fit_statsmodels_expression  # noqa: E402 - optional dependency guards must run first


def test_glm_contrasts_use_statsmodels_link_and_feature_order():
    labels = pd.DataFrame(
        {"group": ["a"] * 12 + ["b"] * 12}, index=[str(i) for i in range(24)]
    )
    values = np.random.default_rng(47).negative_binomial(7, 0.6, (24, 8))
    adata = ad.AnnData(csc_matrix(values), obs=labels)
    family = sm.families.NegativeBinomial(alpha=0.7)
    fit = fit_statsmodels_expression(
        adata, design="~group", regression_model=sm.GLM, family=family
    )
    vector = fit.cond(group="b") - fit.cond(group="a")
    result = (
        fit.test_contrasts({"b": vector}).set_index("variable").reindex(adata.var_names)
    )
    for index, column in enumerate(values.T):
        expected = sm.GLM(column, fit.design, family=family).fit().t_test(vector)
        assert result["log_fc"].iloc[index] == pytest.approx(expected.effect.item())
        assert result["p_value"].iloc[index] == pytest.approx(expected.pvalue.item())


def test_mixed_model_preserves_degenerate_feature_and_group_order():
    rng = np.random.default_rng(728)
    donor = np.repeat(np.arange(16), 4)
    group = np.repeat(["a", "b"], 32)
    labels = pd.DataFrame(
        {"group": group, "donor": donor}, index=[str(i) for i in range(len(donor))]
    )
    values = rng.normal(size=(len(donor), 6)) + rng.normal(size=(16, 6))[donor] * 2
    values[:, 0] += (group == "b") * 4
    values[:, 1] = 0
    adata = ad.AnnData(values, obs=labels)
    fit = fit_statsmodels_expression(adata, design="~group + (1|donor)")
    vector = fit.contrast(column="group", baseline="a", group_to_compare="b")
    result = fit.test_contrasts({"b": vector, "a": -vector})
    pd.testing.assert_frame_equal(
        result, fit.test_contrasts({"b": vector.to_numpy()[None, :], "a": -vector})
    )
    assert len(fit.models) == adata.n_vars
    original_values = adata.X[:, 0].copy()
    adata.X[:, 0] = 0
    np.testing.assert_array_equal(fit.models[0].model.endog, original_values)
    b = result.query("contrast == 'b'").set_index("variable")
    a = result.query("contrast == 'a'").set_index("variable").reindex(b.index)
    assert b.loc["1", ["p_value", "log_fc", "adj_p_value"]].isna().all()
    assert b.loc["0", "log_fc"] > 1
    pd.testing.assert_series_equal(b["log_fc"], -a["log_fc"])
    pd.testing.assert_series_equal(b["p_value"], a["p_value"])


def test_per_feature_fit_owns_dense_response_and_accepts_row_contrast():
    rng = np.random.default_rng(221)
    values = rng.normal(size=(12, 5))
    design = pd.DataFrame(
        {"Intercept": np.ones(12), "trend": np.linspace(-1, 1, 12)},
        index=[str(i) for i in range(12)],
    )
    data = ad.AnnData(values.copy(), obs=pd.DataFrame(index=design.index))
    options = {"regression_model": sm.OLS, "hasconst": True}
    reference = fit_statsmodels_expression(data, design=design, **options)
    target = fit_statsmodels_expression(data, design=design, **options)
    ols = fit_statsmodels_expression(data, design=design)
    contrast = np.array([0, 1])
    expected = reference.test_contrasts(contrast)
    data.X[:] = 200
    pd.testing.assert_frame_equal(
        expected, target.test_contrasts(contrast[None, :]), check_exact=True
    )
    pd.testing.assert_frame_equal(
        ols.test_contrasts(contrast), ols.test_contrasts(contrast[None, :])
    )
