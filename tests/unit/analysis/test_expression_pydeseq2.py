import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("pydeseq2")
pytest.importorskip("formulaic_contrasts")
from scipy.sparse import csr_matrix  # noqa: E402 - optional dependency guards must run first

from alphadiana.analysis.expression_pydeseq2 import fit_pydeseq2_expression  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def samples():
    rng = np.random.default_rng(429)
    groups = np.repeat(["a", "b"], 8)
    values = rng.negative_binomial(8, 0.4, (len(groups), 30))
    values[groups == "b", :4] *= 3
    values[:, -1] = 0
    names = pd.Index([f"sample_{i}" for i in range(len(groups))])
    adata = ad.AnnData(
        np.sqrt(values), obs=pd.DataFrame({"group": groups}, index=names)
    )
    adata.layers["counts"] = csr_matrix(values)
    adata.var["keep"] = np.arange(adata.n_vars) != 17
    return adata


def test_pydeseq2_reuses_fit_and_preserves_count_layer(samples):
    fit = fit_pydeseq2_expression(
        samples,
        design="~group",
        layer="counts",
        mask="keep",
        n_cpus=1,
        quiet=True,
    )
    compare = fit.contrast(column="group", baseline="a", group_to_compare="b")
    pd.testing.assert_series_equal(compare, fit.cond(group="b") - fit.cond(group="a"))
    results = fit.test_contrasts({"b": compare, "a": -compare}, quiet=True)
    assert results["contrast"].unique().tolist() == ["b", "a"]
    forward = results.query("contrast == 'b'").set_index("variable")
    reverse = results.query("contrast == 'a'").set_index("variable")
    assert "17" not in forward.index
    assert forward.loc["29", ["p_value", "adj_p_value"]].isna().all()
    pd.testing.assert_series_equal(
        forward["log_fc"], -reverse["log_fc"].reindex(forward.index)
    )
    inspected = fit.design
    inspected.loc[:, compare.index[-1]] = 0
    pd.testing.assert_frame_equal(
        results, fit.test_contrasts({"b": compare, "a": -compare}, quiet=True)
    )
    assert samples.layers["counts"].format == "csr"
    assert np.any(samples.X != np.floor(samples.X))


def test_pydeseq2_validates_counts_and_sample_design(samples):
    with pytest.raises(ValueError, match="integer expression counts"):
        fit_pydeseq2_expression(samples, design="~group", n_cpus=1)
    design = pd.DataFrame({"Intercept": 1}, index=samples.obs_names[::-1])
    with pytest.raises(ValueError, match="observation axis"):
        fit_pydeseq2_expression(samples, design=design, layer="counts", n_cpus=1)


def test_pydeseq2_normalizes_numeric_design_and_rejects_override(samples):
    design = pd.DataFrame(
        {
            "intercept": pd.array(np.ones(samples.n_obs), dtype="Int64"),
            "treatment": pd.array(samples.obs["group"].eq("b"), dtype="Float64"),
        },
        index=samples.obs_names,
    )
    fit = fit_pydeseq2_expression(
        samples,
        design=design,
        layer="counts",
        n_cpus=1,
        quiet=True,
    )
    assert fit.design.columns.to_list() == design.columns.to_list()
    assert len(fit.test_contrasts(np.array([0, 1]), quiet=True)) == samples.n_vars
    with pytest.raises(ValueError, match="instead of design_factors"):
        fit_pydeseq2_expression(
            samples,
            design=design,
            layer="counts",
            n_cpus=1,
            design_factors=["group"],
        )
