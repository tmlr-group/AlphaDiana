import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
scipy_sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("formulaic_contrasts")
pytest.importorskip("statsmodels")


@pytest.fixture
def samples():
    table = pd.DataFrame(
        {"condition": pd.Categorical(["reference", "case"] * 4), "batch": ["a", "a", "b", "b"] * 2},
        index=[f"s{i}" for i in range(8)],
    )
    matrix = np.array([[2, 9, 2], [5, 9, 2], [2, 1, 8], [8, 4, 5], [3, 2, 2], [5, 4, 4], [4, 3, 5], [8, 5, 7]])
    return ad.AnnData(
        matrix, obs=table,
        var=pd.DataFrame({"selected": [True, False, True]}, index=["g0", "g1", "g2"]),
        layers={"values": scipy_sparse.csr_matrix(matrix)},
    )


def test_ols_design_and_named_contrasts(samples):
    import statsmodels.api as sm

    from alphadiana.analysis.expression_ols import fit_ols_expression

    fit = fit_ols_expression(samples, design="~ condition + batch", layer="values", mask="selected")
    assert fit.design.index.equals(samples.obs_names)
    vector = fit.contrast(column="condition", baseline="reference", group_to_compare="case")
    assert vector.index.equals(fit.design.columns)
    table = fit.test_contrasts({"case": vector, "reference": -vector})
    for gene in ("g0", "g2"):
        expected = sm.OLS(samples[:, gene].X.ravel(), fit.design).fit().t_test(vector)
        observed = table.loc[(table.variable == gene) & (table.contrast == "case")].iloc[0]
        assert observed.log_fc == pytest.approx(expected.effect.item())
        assert observed.t_value == pytest.approx(expected.tvalue.item())
        assert observed.p_value == pytest.approx(expected.pvalue.item())
    assert table.groupby("contrast", sort=False).size().to_dict() == {"case": 2, "reference": 2}
    assert np.all(table.adj_p_value >= table.p_value)
    expected = fit.test_contrasts(vector)
    numeric_fit = fit_ols_expression(samples[:, ["g0", "g2"]], design=fit.design.to_numpy())
    pd.testing.assert_frame_equal(numeric_fit.test_contrasts(vector.to_numpy()), expected)


def test_ols_rejects_misaligned_inputs_and_zero_contrast(samples):
    from alphadiana.analysis.expression_ols import fit_ols_expression

    fit = fit_ols_expression(samples, design="~ condition + batch")
    with pytest.raises(ValueError, match="observation axis"):
        fit_ols_expression(samples, design=fit.design.iloc[::-1])
    vector = fit.contrast(column="condition", baseline="reference", group_to_compare="case")
    with pytest.raises(ValueError, match="design columns in order"):
        fit.test_contrasts(vector.iloc[::-1])
    with pytest.raises(ValueError, match="all zeros"):
        fit.test_contrasts(np.zeros(fit.design.shape[1]))
