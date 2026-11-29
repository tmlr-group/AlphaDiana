import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("numba")

from alphadiana.analysis import milo_abundance as milo  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def cells():
    data = ad.AnnData(obs=pd.DataFrame(index=list("abcdef")))
    data.obs["sample"] = pd.Categorical(
        ["S1", "S1", "S2", "S2", "S3", "S3"],
        categories=["S3", "S1", "S2", "unused"],
    )
    data.obs["condition"] = pd.Categorical(["A", "A", "A", "A", "B", "B"])
    data.obsm["custom_rep"] = np.arange(6, dtype=np.float32)[:, None]
    data.uns["named"] = {"params": {"use_rep": "custom_rep"}}
    graph = np.roll(np.eye(6, dtype=np.float32), 1, axis=1)
    graph += graph.T.copy()
    data.obsp["named_connectivities"] = sparse.csr_matrix(graph * 0.5)
    data.obsp["named_distances"] = sparse.csr_matrix(
        graph * np.abs(np.arange(6)[:, None] - np.arange(6))
    )
    return data


def test_neighborhood_centers_and_sample_axes(cells):
    data = milo.make_milo_neighborhoods(cells, prop=1, neighbors_key="named", copy=True)
    assert "nhoods" not in cells.obsm
    assert data.uns["nhood_neighbors_key"] == "named"
    assert data.obs["nhood_ixs_random"].tolist() == [1] * 6
    assert data.obs["nhood_ixs_refined"].tolist() == [1, 1, 1, 1, 0, 0]
    assert data.obs["nhood_kth_distance"].tolist() == [5, 1, 1, 1, 0, 0]
    samples = milo.count_milo_neighborhoods(data, sample_col="sample")
    assert samples.obs_names.tolist() == ["S3", "S1", "S2", "unused"]
    assert samples.var["index_cell"].tolist() == list("abcd")
    np.testing.assert_array_equal(
        samples.X.toarray(), [[1, 0, 0, 1], [2, 2, 1, 0], [0, 1, 2, 2], [0, 0, 0, 0]]
    )


def test_subset_keeps_axes_and_updates_spatial_fdr(cells, monkeypatch):
    milo.make_milo_neighborhoods(cells, prop=1, neighbors_key="named")
    samples = milo.count_milo_neighborhoods(cells, sample_col="sample")

    def fit(counts, lib_size, metadata, design, contrast, references):
        assert metadata.index.tolist() == ["S3", "S1"]
        np.testing.assert_array_equal(counts, [[1, 2], [0, 2], [0, 1], [1, 0]])
        np.testing.assert_array_equal(lib_size, [2, 5])
        assert design == "~condition + 0"
        assert contrast == "conditionB-conditionA"
        assert references == {"conditionA"}
        return pd.DataFrame({"PValue": [0.1, 0.2, 0.5, 0.8]})

    samples.var["stale"] = 123
    samples.uns["da_nhoods_columns"] = ["stale"]
    monkeypatch.setattr(milo, "_pydeseq2_abundance", fit)
    result = milo.fit_milo_abundance(
        cells,
        samples,
        design="~condition",
        model_contrasts="conditionB-conditionA",
        subset_samples=["S1", "S3"],
    )
    assert samples.obs_names.tolist() == ["S3", "S1", "S2", "unused"]
    assert "stale" not in samples.var
    assert result.index.equals(samples.var_names)
    np.testing.assert_allclose(result["SpatialFDR"], [8 / 15, 8 / 15, 8 / 11, 0.8])


def test_inconsistent_sample_metadata_fails_before_writing(cells):
    milo.make_milo_neighborhoods(cells, prop=1, neighbors_key="named")
    samples = milo.count_milo_neighborhoods(cells, sample_col="sample")
    cells.obs.loc["a", "condition"] = "B"
    with pytest.raises(ValueError, match="single value"):
        milo.fit_milo_abundance(cells, samples, design="~condition")
    assert samples.obs.empty
    assert "PValue" not in samples.var


@pytest.mark.parametrize("use_rep", [None, "X"])
def test_neighbors_can_use_small_expression_matrix(cells, use_rep):
    cells = ad.AnnData(np.arange(6, dtype=np.float32)[:, None], obs=cells.obs)
    graph = np.ones((6, 6)) - np.eye(6)
    cells.obsp["connectivities"] = sparse.csr_matrix(graph)
    cells.obsp["distances"] = sparse.csr_matrix(graph)
    cells.uns["neighbors"] = {"params": {"use_rep": use_rep}}
    milo.make_milo_neighborhoods(cells, prop=1)
    assert cells.obsm["nhoods"].shape[1] > 0


def test_mixed_design_preserves_boolean_covariate(cells, monkeypatch):
    pytest.importorskip("formulaic_contrasts")
    from alphadiana.analysis import _milo_glmm

    cells.obs["sample"] = cells.obs_names
    cells.obs["condition"] = [True, False] * 3
    cells.obs["donor"] = pd.Categorical(["D1", "D1", "D2", "D2", "D3", "D3"])
    milo.make_milo_neighborhoods(cells, prop=1, neighbors_key="named")
    samples = milo.count_milo_neighborhoods(cells, sample_col="sample")

    def fit(counts, design, indicators, offset, *, contrast, **kwargs):
        assert design.shape == (6, 1)
        np.testing.assert_array_equal(design[:, 0], [1, 0] * 3)
        np.testing.assert_array_equal(contrast, [1])
        assert [name for name, _ in indicators] == ["donor"]
        return pd.DataFrame(
            {"logFC": [1.0] * 4, "PValue": [0.5] * 4, "Converged": [False] * 4}
        )

    monkeypatch.setattr(_milo_glmm, "fit_nb_glmm_nhoods", fit)
    with pytest.warns(
        RuntimeWarning, match="4 of 4 neighborhood fits did not converge"
    ):
        milo.fit_milo_abundance(
            cells,
            samples,
            design="~condition + (1 | donor)",
            model_contrasts="condition",
        )
