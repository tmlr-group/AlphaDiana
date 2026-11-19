import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("statsmodels")

from alphadiana.analysis.mcfarland_study import (
    mcfarland_sensitivity_input,
    regress_mcfarland_sensitivity,
)


def test_sensitivity_keeps_log_fold_change_order_and_fits_two_bh_families():
    obs = pd.DataFrame(
        {
            "perturbation": ["control"] + ["Dabrafenib"] * 5 + ["other"],
            "SangerModelID": ["b", "a", "b", "c", "b", "d", "a"],
            "ln_ic50_GDSC2": [np.nan, 1.0, -1.0, 2.0, -1.0, np.nan, 100.0],
        },
        index=[f"cell_{i}" for i in range(7)],
    )
    cells = ad.AnnData(obs=obs)
    effects = pd.DataFrame(
        {"g1": [1.5, 7, 5.2, 4.0], "g2": [2.0, 9, -2.0, 0.3], "zero": 0},
        index=["b", "d", "c", "a"],
    )
    sensitivity, aligned = mcfarland_sensitivity_input(cells, effects)
    assert sensitivity.index.tolist() == aligned.index.tolist() == ["b", "c", "a"]
    assert sensitivity.tolist() == [-1.0, 2.0, 1.0]
    results = regress_mcfarland_sensitivity(sensitivity, aligned)
    assert results.index.tolist() == ["g1", "g2"]
    np.testing.assert_allclose(
        results.loc["g1", ["slope", "intercept"]].to_numpy(dtype=float),
        [1.235714285714286, 2.742857142857143],
    )
    for term in ("slope", "intercept"):
        simple = results[f"{term}_pval"].sort_values().to_numpy()
        adjusted = results[f"{term}_pval_corrected"].sort_values().to_numpy()
        np.testing.assert_allclose(adjusted, [min(2 * simple[0], simple[1]), simple[1]])

    with pytest.raises(ValueError, match="cell-line order"):
        regress_mcfarland_sensitivity(sensitivity.iloc[::-1], aligned)


def test_sensitivity_reports_conflicting_measurements():
    obs = pd.DataFrame(
        {
            "perturbation": ["Dabrafenib", "Dabrafenib"],
            "SangerModelID": ["s", "s"],
            "ln_ic50_GDSC2": [0, 1],
        },
        index=["a", "b"],
    )
    with pytest.raises(ValueError, match="one measured log IC50"):
        mcfarland_sensitivity_input(
            ad.AnnData(obs=obs), pd.DataFrame({"g": [0.1]}, index=["s"])
        )
