import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("statsmodels")

from alphadiana.analysis.gene_set_scores import plot_gene_set_scores, score_gene_sets  # noqa: E402 - optional dependency guards must run first


@pytest.mark.parametrize("as_sparse", [False, True])
def test_gene_set_scores_follow_the_cell_axis(as_sparse, tmp_path):
    matrix = np.array([[2.0, 4.0, 10.0], [3.0, 8.0, 14.0], [0.0, 0.0, 12.0]])
    x = sparse.csr_matrix(matrix) if as_sparse else matrix
    data = ad.AnnData(
        X=x,
        obs=pd.DataFrame(index=["a", "b", "c"]),
        var=pd.DataFrame(index=["g1", "g2", "g3"]),
    )
    scores = score_gene_sets(
        data, gene_sets={"A/B": ["g1", "g3", "missing"], "unmeasured": ["absent"]}
    )
    np.testing.assert_array_equal(scores["A/B"], [6, 8.5, 6])
    part = data[["c", "a"]].copy()
    path = tmp_path / "scores.h5ad"
    part.write_h5ad(path)
    restored = ad.read_h5ad(path)
    np.testing.assert_array_equal(restored.obsm["gene_set_scores"][:, 0], [6, 6])
    assert (
        restored.uns["gene_set_scores"]["gene_sets"].loc["A/B", "all_genes"]
        == "g1|g3|missing"
    )


def test_small_seurat_gene_pool_produces_finite_scores():
    data = ad.AnnData(np.array([[1, 2], [2, 5], [3, 7]]))
    result = score_gene_sets(data, gene_sets={"first": ["0"]}, method="seurat")
    np.testing.assert_array_equal(result["first"], [-0.5, -1.5, -2.0])


def test_zero_measured_sets_advance_the_supplied_rng():
    base = np.arange(40).reshape(1, -1) + np.arange(3).reshape(-1, 1)
    data = ad.AnnData(base)
    rng = np.random.default_rng(42)
    kwargs = {"method": "seurat", "n_bins": 4, "ctrl_size": 2, "random_state": rng}
    assert score_gene_sets(data, gene_sets={"miss": ["missing"]}, **kwargs).shape == (
        3,
        0,
    )
    result = score_gene_sets(data, gene_sets={"match": ["5"]}, **kwargs)
    np.testing.assert_array_equal(result["match"], [0.5] * 3)


def test_dotplot_preserves_saved_target_identity_and_can_save(tmp_path):
    pytest.importorskip("scanpy")
    data = ad.AnnData(np.array([[1.0, 2.0], [3.0, 7.0], [3.0, 8.0]]))
    data.obs["group"] = pd.Categorical(["a", "a", "b"])
    groups = {"first": {"target": ["0"]}, "second": {"target": ["1"]}}
    score_gene_sets(data, gene_sets=groups, nested=True)
    with pytest.raises(ValueError, match="does not match"):
        plot_gene_set_scores(
            data, groupby="group", gene_sets=groups, categories=["second"]
        )
    result = tmp_path / "dotplot.png"
    plot = plot_gene_set_scores(
        data,
        groupby="group",
        gene_sets=groups,
        categories=["first"],
        save=result,
        swap_axes=False,
    )
    assert result.is_file()
    assert plot.dot_color_df.loc["a", "target"] == 2


def test_interaction_dotplot_groups_saved_labels_across_categories(monkeypatch):
    pytest.importorskip("scanpy")
    from alphadiana.analysis import gene_set_scores

    def load(source, *, category_name):
        assert (source, category_name) == ("dgidb", "interaction_type")
        return {"inhibitor": {"target": ["1"]}, "Unknown/Other": {"target": ["0"]}}

    monkeypatch.setattr(gene_set_scores, "load_interaction_gene_sets", load)
    data = ad.AnnData(np.array([[1.0, 2.0], [3.0, 7.0], [3.0, 8.0]]))
    data.obs["group"] = pd.Categorical(["a", "a", "b"])
    score_gene_sets(data, gene_sets={"target": ["0"]})
    plot = plot_gene_set_scores(
        data,
        groupby="group",
        source="dgidb",
        category_name="interaction_type",
        categories=["inhibitor", "Unknown/Other"],
    )
    assert plot.dot_color_df.columns.tolist() == ["target", "target"]
    np.testing.assert_array_equal(plot.dot_color_df.loc["a"], [2, 2])
    assert list(plot.var_groups.labels) == ["inhibitor", "Unknown/Other"]
    with pytest.raises(ValueError, match="explicit gene_sets"):
        plot_gene_set_scores(data, groupby="group", gene_sets={}, source="dgidb")
