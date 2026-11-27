import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")

from alphadiana.analysis.cell_type_composition import count_cell_types, prepare_sccoda  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.sccoda import _inclusion_threshold  # noqa: E402 - optional dependency guards must run first


def test_counts_keep_composite_samples_and_align_external_covariates():
    data = ad.AnnData(
        obs=pd.DataFrame(
            {
                "donor": ["Z", "A", "Z", "Z"],
                "visit": ["one", "one", "one", "two"],
                "type": pd.Categorical(["B", "T", "T", "B"], categories=["T", "B"]),
            },
            index=["c1", "c2", "c3", "c4"],
        )
    )
    covariates = pd.DataFrame(
        {"condition": ["control", "treated", "control"]},
        index=["Z-one", "Z-two", "A-one"],
    )
    result = count_cell_types(
        data, cell_type="type", sample=["donor", "visit"], covariate_df=covariates
    )
    assert result.obs_names.tolist() == ["Z-one", "A-one", "Z-two"]
    assert result.var_names.tolist() == ["T", "B"]
    assert result.obs["condition"].tolist() == ["control", "control", "treated"]
    np.testing.assert_array_equal(result.X, [[1, 1], [1, 0], [0, 1]])
    assert "scCODA_sample_id" not in data.obs


def test_automatic_reference_uses_raw_counts_before_replacing_zeros():
    pytest.importorskip("patsy")
    counts = ad.AnnData(sparse.csr_matrix([[10, 10, 0], [10, 10, 1], [10, 10, 5]]))
    counts.var_names = ["A", "B", "rare"]
    counts.obs["condition"] = pd.Categorical(["a", "b", "b"])
    prepared = prepare_sccoda(counts, formula="condition")
    assert prepared.uns["scCODA_params"]["reference_cell_type"] == "A"
    assert prepared.uns["scCODA_params"]["covariate_names"] == ["condition[T.b]"]
    np.testing.assert_array_equal(prepared.obsm["covariate_matrix"], [[0], [1], [1]])
    np.testing.assert_array_equal(
        prepared.obsm["sample_counts"].ravel(), [20.5, 21, 25]
    )
    assert prepared.X[0, 2] == 0.5
    assert counts.X[0, 2] == 0


def test_credible_threshold_is_strict_and_rounded_down():
    probabilities = np.array([1, 0.87525, 0.5, 0])
    assert _inclusion_threshold(probabilities, 0.1) == 0.875
    assert _inclusion_threshold(np.array([0.75]), 0.25) == 1.0
    assert _inclusion_threshold(np.array([0.75]), 0.26) == 0.75


def test_cell_type_column_can_have_internal_sample_name():
    obs = pd.DataFrame(
        {"sample": ["a", "b"], "scCODA_sample_id": ["B", "T"]},
        index=["c1", "c2"],
    )
    result = count_cell_types(
        ad.AnnData(obs=obs), cell_type="scCODA_sample_id", sample="sample"
    )
    assert result.var_names.tolist() == ["B", "T"]
    np.testing.assert_array_equal(result.X, [[1, 0], [0, 1]])


def test_fit_roundtrip_and_summary_preserve_effect_axes(tmp_path):
    pytest.importorskip("patsy")
    pytest.importorskip("arviz")
    pytest.importorskip("numpyro")
    from alphadiana.analysis.sccoda import (
        credible_sccoda_effects,
        fit_sccoda,
        sccoda_arviz,
        update_sccoda_effects,
    )

    counts = ad.AnnData(
        np.array([[20, 15, 25], [22, 16, 23], [18, 25, 20], [17, 29, 21]]),
        obs=pd.DataFrame(
            {
                "condition": pd.Categorical(
                    ["control", "control", "Drug/A", "Drug/A"],
                    categories=["control", "Drug/A"],
                )
            },
            index=["a", "b", "c", "d"],
        ),
        var=pd.DataFrame(index=pd.Index(["B", "T", "myeloid"], name="original_axis")),
    )
    prepared = prepare_sccoda(counts, formula="condition", reference_cell_type="B")
    with pytest.raises(ValueError, match="retain their prepared order"):
        fit_sccoda(prepared[:, ::-1])
    fitted = fit_sccoda(prepared, num_warmup=30, num_samples=35)
    intercepts, effects = update_sccoda_effects(fitted, est_fdr=0.2, ci_prob=0.8, ci_kind="eti")
    assert "ETI 80% lower" in effects
    assert intercepts.index.name == "Cell Type"
    assert fitted.var_names.name == "original_axis"
    with pytest.raises(ValueError, match="retain their prepared order"):
        sccoda_arviz(fitted[::-1])
    with pytest.raises(ValueError, match="retain their prepared order"):
        credible_sccoda_effects(fitted[:, ::-1])
    reprepared = prepare_sccoda(fitted, formula="condition", reference_cell_type="T")
    with pytest.raises(ValueError, match="Run fit_sccoda"):
        credible_sccoda_effects(reprepared)

    filename = tmp_path / "composition.h5ad"
    with ad.settings.override(allow_write_nullable_strings=True):
        fitted.write_h5ad(filename)
    restored = ad.read_h5ad(filename)
    threshold = restored.uns["scCODA_params"]["threshold_prob"]
    pd.testing.assert_series_equal(
        credible_sccoda_effects(fitted), credible_sccoda_effects(restored)
    )
    credible_sccoda_effects(restored, est_fdr=0.99)
    assert restored.uns["scCODA_params"]["threshold_prob"] == threshold
    archive = sccoda_arviz(restored, num_prior_samples=0, posterior_predictive=False)
    assert archive.posterior.cell_type.values.tolist() == ["B", "T", "myeloid"]
    assert archive.posterior.covariate.values.tolist() == ["condition[T.Drug/A]"]
