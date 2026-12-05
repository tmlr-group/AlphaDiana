import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("numba", reason="MiLO profile requires alphadiana-bio[bio-statistics]")

from alphadiana.analysis.milo_abundance import (  # noqa: E402 - optional dependency guards must run first
    add_milo_sample_covariates,
    count_milo_neighborhoods,
)
from alphadiana.analysis.milo_groups import (  # noqa: E402 - optional dependency guards must run first
    _group_pseudobulk,
    add_milo_neighborhood_expression,
    annotate_milo_cells_from_groups,
    group_milo_neighborhoods,
)


@pytest.fixture
def inputs():
    cells = ad.AnnData(
        np.array([[1, 2], [3, 4], [5, 6], [7, 8]]),
        obs=pd.DataFrame(
            {
                "sample": ["z", "z", "a", "a"],
                "condition": pd.Categorical(["b", "b", "a", "a"]),
                "nhood_ixs_refined": [1, 1, 1, 0],
                "nhood_kth_distance": [1, 1, 1, 0],
            },
            index=["c0", "c1", "c2", "c3"],
        ),
    )
    cells.obsm["nhoods"] = sparse.csr_matrix(
        np.array([[1, 1, 0], [1, 0, 0], [0, 1, 1], [0, 0, 1]], dtype=bool)
    )
    return cells, count_milo_neighborhoods(cells, sample_col="sample")


def test_neighborhood_expression_handles_dense_and_sparse(inputs):
    cells, neighborhoods = inputs
    cells.layers["raw"] = sparse.csr_matrix(cells.X * 2)
    dense = add_milo_neighborhood_expression(cells, neighborhoods)
    sparse_result = add_milo_neighborhood_expression(cells, neighborhoods, layer="raw")
    np.testing.assert_array_equal(dense.toarray(), [[2, 3], [3, 4], [6, 7]])
    np.testing.assert_array_equal(sparse_result.toarray(), dense.toarray() * 2)
    with pytest.raises(ValueError, match="center cells"):
        add_milo_neighborhood_expression(cells, neighborhoods[:, ::-1].copy())


def test_sample_and_cell_annotations_follow_their_own_axes(inputs):
    cells, neighborhoods = inputs
    result = add_milo_sample_covariates(cells, neighborhoods, covariates=["condition"])
    assert result.index.tolist() == ["a", "z"]
    assert result["condition"].tolist() == ["a", "b"]
    neighborhoods.obs["age"] = [22, 33]
    result = add_milo_sample_covariates(cells, neighborhoods, covariates=["condition"])
    assert result["age"].tolist() == [22, 33]
    with pytest.raises(ValueError, match="Samples missing from cell observations"):
        add_milo_sample_covariates(cells[:2], neighborhoods, covariates=["condition"])
    pd.testing.assert_frame_equal(neighborhoods.obs, result)
    neighborhoods.var["nhood_groups"] = pd.Categorical(["b", "a", None])
    labels = annotate_milo_cells_from_groups(cells, neighborhoods)
    assert labels.iloc[:3].tolist() == ["b", "b", "a"]
    assert pd.isna(labels.iloc[3])


def test_group_pruning_rejects_discordant_signs_and_preserves_subset(inputs):
    pytest.importorskip("igraph")
    _, neighborhoods = inputs
    neighborhoods.var["SpatialFDR"] = [0.01, 0.01, 0.5]
    neighborhoods.var["logFC"] = [1.0, -1.0, -1.2]
    neighborhoods.varp["nhood_connectivities"] = sparse.csr_matrix(
        np.array([[0, 6, 0], [6, 0, 1], [0, 1, 0]])
    )
    groups = group_milo_neighborhoods(neighborhoods)
    assert groups.iloc[0] != groups.iloc[1]
    assert groups.iloc[1] == groups.iloc[2]
    groups = group_milo_neighborhoods(
        neighborhoods, subset_nhoods=[0, 1], merge_discord=True
    )
    assert groups.iloc[0] == groups.iloc[1]
    assert pd.isna(groups.iloc[2])

    selected = pd.Series([True, False, False], index=["2", "0", "1"], dtype="boolean")
    groups = group_milo_neighborhoods(neighborhoods, subset_nhoods=selected)
    assert groups.notna().tolist() == [False, False, True]


def test_saved_center_ids_survive_cell_row_reordering(inputs):
    cells, neighborhoods = inputs
    cells.uns["nhood_center_ids"] = ["c0", "c1", "c2"]
    cells.obsm["X_umap"] = np.arange(8).reshape(4, 2)
    neighborhoods.var["nhood_groups"] = pd.Categorical(["a", "a", "b"])
    labels = annotate_milo_cells_from_groups(cells, neighborhoods)
    expected = add_milo_neighborhood_expression(cells, neighborhoods).toarray()
    reordered = cells[["c2", "c0", "c3", "c1"]].copy()
    recounted = count_milo_neighborhoods(reordered, sample_col="sample")
    pd.testing.assert_frame_equal(
        neighborhoods.var.drop(columns="nhood_groups"), recounted.var
    )
    np.testing.assert_array_equal(recounted.X.toarray(), neighborhoods.X.toarray())
    actual = add_milo_neighborhood_expression(reordered, neighborhoods).toarray()
    np.testing.assert_array_equal(actual, expected)
    pd.testing.assert_series_equal(
        annotate_milo_cells_from_groups(reordered, neighborhoods),
        labels.reindex(reordered.obs_names),
    )
    from alphadiana.analysis.milo_visualization import build_milo_neighborhood_graph

    build_milo_neighborhood_graph(reordered, neighborhoods)
    np.testing.assert_array_equal(
        neighborhoods.varm["X_milo_graph"], cells.obsm["X_umap"][:3]
    )


def test_group_pseudobulk_uses_distinct_observed_tuples():
    pytest.importorskip("scanpy")
    cells = ad.AnnData(
        np.array([[1, 2], [3, 4], [5, 6], [7, 8]]),
        obs=pd.DataFrame(
            {
                "sample": ["donor_1", "donor", "donor_1", "unused"],
                "group": ["x", "1_x", "x", None],
            },
            index=["c0", "c1", "c2", "c3"],
        ),
    )
    bulk = _group_pseudobulk(cells, ["sample", "group"], "group", None)
    assert list(bulk.obs.itertuples(index=False, name=None)) == [
        ("donor", "1_x"),
        ("donor_1", "x"),
    ]
    np.testing.assert_array_equal(bulk.X, [[3, 4], [6, 8]])
