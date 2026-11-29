import pytest

ad = pytest.importorskip("anndata")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
sparse = pytest.importorskip("scipy.sparse")
scanpy = pytest.importorskip("scanpy", minversion="1.13")


@pytest.fixture
def cells():
    values = np.array([[1, 9], [3, 0], [7, 4], [2, 4], [0, 1], [3, 0]])
    obs = pd.DataFrame(
        {
            "sample": pd.Categorical(["b", "a", "a", "b", "b", "a"], categories=["b", "a", "unused"], ordered=True),
            "celltype": ["T", "B", "B", "T", "B", "T"],
            "condition": ["control", "case", "case", "control", "control", "case"],
            "partially_missing": [None, "observed", "observed", None, None, "observed"],
            "varies": [1, 2, 3, 4, 5, 6],
            "absent": [None] * 6,
        },
        index=pd.Index([f"c{i}" for i in range(6)], dtype=object),
    )
    return ad.AnnData(
        values,
        obs=obs,
        var=pd.DataFrame({"type": ["gene", "gene"]}, index=["g0", "g1"]),
        layers={"counts": sparse.csr_matrix(values)},
        obsm={"rep": pd.DataFrame(values[:, :1], index=obs.index, columns=["component"])},
    )


@pytest.mark.parametrize("mode", ["sum", "mean", "var", "median", "count_nonzero"])
def test_pseudobulk_preserves_axes_values_and_constant_metadata(cells, mode):
    from alphadiana.analysis.pseudobulk import aggregate_pseudobulk

    result = aggregate_pseudobulk(cells, target_col="sample", groups_col="celltype", layer_key="counts", mode=mode)
    expected = scanpy.get.aggregate(cells, by=["sample", "celltype"], func=mode, layer="counts")
    pd.testing.assert_index_equal(result.obs_names, expected.obs_names)
    pd.testing.assert_frame_equal(result.var, cells.var)
    np.testing.assert_array_equal(result.X, expected.layers[mode])
    np.testing.assert_array_equal(result.X, result.layers[mode])
    assert result.obs["condition"].to_list() == ["control", "control", "case", "case"]
    assert result.obs["partially_missing"].isna().to_list() == [True, True, False, False]
    assert "varies" not in result.obs
    assert "absent" not in result.obs


def test_embedding_pseudobulk_retains_named_components(cells):
    from alphadiana.analysis.pseudobulk import aggregate_pseudobulk

    result = aggregate_pseudobulk(cells, target_col="sample", embedding_key="rep", mode="sum")
    assert result.var_names.to_list() == ["component"]
    assert result.obs_names.to_list() == ["b", "a"]
    np.testing.assert_array_equal(result.X, [[3], [13]])
    with pytest.raises(ValueError, match="either"):
        aggregate_pseudobulk(cells, target_col="sample", layer_key="counts", embedding_key="rep")
