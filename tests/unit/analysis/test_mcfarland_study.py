import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("statsmodels")

from alphadiana.analysis.mcfarland_study import (  # noqa: E402 - optional dependency guards must run first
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
    assert results.columns.tolist() == [
        "gene",
        "slope",
        "intercept",
        "slope_pval",
        "intercept_pval",
        "slope_pval_corrected",
        "intercept_pval_corrected",
        "-log10(slope_pval_corrected)",
        "-log10(intercept_pval_corrected)",
    ]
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


def test_nonfinite_expression_cannot_pollute_other_genes_adjusted_values():
    sensitivity = pd.Series([-1.0, 0.5, 1.0, 3.0], index=list("abcd"))
    effects = pd.DataFrame(
        {"complete": [4.0, 3.0, 7.0, 9.0], "incomplete": [1.0, 2.0, np.nan, 3.0]},
        index=sensitivity.index,
    )
    with pytest.raises(ValueError, match="log fold changes must be finite"):
        regress_mcfarland_sensitivity(sensitivity, effects)


def test_failed_annotation_does_not_publish_partial_columns(monkeypatch):
    from alphadiana.analysis import mcfarland_study as study

    obs = pd.DataFrame({"perturbation": ["control", "drug"]}, index=["a", "b"])
    cells = ad.AnnData(obs=obs)

    def cell_lines(data, **kwargs):
        data.obs["cell_line_name"] = ["A", "B"]

    def mechanisms(data, **kwargs):
        data.obs["moa"] = ["unspecified", "measured"]
        data.obs["target"] = ["unspecified", "target"]

    def sensitivity(data, *, dataset, **kwargs):
        if dataset == "gdsc_2" and fails:
            raise FileNotFoundError("no GDSC2 source")
        data.obs["ln_ic50_gdsc"] = [np.nan, 4] if dataset == "gdsc_1" else [np.nan, 8]
        data.obs["auc_gdsc"] = [np.nan, 2]

    monkeypatch.setattr(study, "annotate_cell_lines", cell_lines)
    monkeypatch.setattr(study, "annotate_mechanism_of_action", mechanisms)
    monkeypatch.setattr(study, "annotate_gdsc_response", sensitivity)
    fails = True
    with pytest.raises(FileNotFoundError, match="no GDSC2"):
        study.annotate_mcfarland_cells(cells)
    pd.testing.assert_frame_equal(cells.obs, obs)

    fails = False
    study.annotate_mcfarland_cells(cells)
    assert cells.obs["moa"].tolist() == ["Control", "measured"]
    assert cells.obs.loc["b", "ln_ic50_GDSC2"] == 8
    with pytest.raises(ValueError, match="output columns already exist"):
        study.annotate_mcfarland_cells(cells)


def test_baseline_scatter_can_retain_masked_unmatched_rows(monkeypatch):
    monkeypatch.setenv("MPLBACKEND", "Agg")
    plt = pytest.importorskip("matplotlib.pyplot")
    from alphadiana.analysis.cell_line_annotations import plot_cell_line_correlation

    profiles = ad.AnnData(
        np.array([[0, 1], [2, 3]]),
        obs=pd.DataFrame({"DepMap_ID": ["a", "b"]}, index=["a", "b"]),
        obsm={
            "bulk_rna_broad": pd.DataFrame([[1, 2], [np.nan, np.nan]], index=["a", "b"])
        },
    )
    correlations = pd.DataFrame([[1.0]], index=["a"], columns=["a"])
    figure = plot_cell_line_correlation(
        profiles, correlations, correlations, include_unmatched=True
    )
    offsets = figure.axes[0].collections[0].get_offsets()
    assert offsets.shape == (4, 2)
    np.testing.assert_array_equal(offsets.mask[:, 0], [False, False, True, True])
    plt.close(figure)


def test_undefined_intercept_probability_does_not_pollute_bh():
    sensitivity = pd.Series(["-1.0", "1.0", "0.0"], index=list("abc"))
    effects = pd.DataFrame(
        {"perfect": [-1.0, 1.0, 0.0], "clean": [0.0, 1.0, 4.0]},
        index=sensitivity.index,
    )
    found = regress_mcfarland_sensitivity(sensitivity, effects)
    assert np.isnan(found.loc["perfect", "intercept_pval_corrected"])
    assert (
        found.loc["clean", "intercept_pval_corrected"]
        == found.loc["clean", "intercept_pval"]
    )
