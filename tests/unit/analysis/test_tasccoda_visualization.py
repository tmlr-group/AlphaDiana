import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("ete4")

from alphadiana.analysis.tasccoda_visualization import (  # noqa: E402 - optional dependency guards must run first
    composition_effect_umap_data,
    plot_composition_effect_umap,
    plot_tasccoda_tree_effects,
    tasccoda_tree_effect_data,
)


@pytest.fixture
def fitted():
    data = ad.AnnData(
        np.ones((2, 3)),
        obs=pd.DataFrame(index=["s1", "s2"]),
        var=pd.DataFrame(index=["B", "T", "M"]),
    )
    data.uns["scCODA_params"] = {
        "sample_names": data.obs_names.tolist(),
        "cell_type_names": data.var_names.tolist(),
        "tree_newick": "((B:1,T:2)AB:3,M:4)B;",
        "node_df": pd.DataFrame(
            {
                "Covariate": ["condition[T.B]_node"] * 4,
                "Node": ["AB", "B", "T", "M"],
                "Final Parameter": [0.3, 0.2, 0.0, -0.4],
            }
        ),
    }
    data.varm["effect_df_condition[T.B]"] = pd.DataFrame(
        {"Effect": [0.5, 0.0, -0.4]}, index=data.var_names
    )
    return data


def test_tree_effect_data_keeps_postorder_and_distinguishes_matching_root(fitted):
    source = tasccoda_tree_effect_data(fitted, covariate="condition[T.B]")
    assert source.index.tolist() == ["B", "T", "AB", "M", "B"]
    assert source["Node effect"].tolist() == [0.2, 0, 0.3, -0.4, 0]
    assert source.loc[source["Leaf"], "Cell effect"].tolist() == [0.5, 0.0, -0.4]
    assert source["Distance"].iloc[:4].tolist() == [1, 2, 3, 4]


def test_umap_effect_data_preserves_cells_and_fit(fitted):
    cells = ad.AnnData(
        obs=pd.DataFrame({"cluster": ["T", "M", "B", None]}, index=list("abcd"))
    )
    result = composition_effect_umap_data(
        cells,
        fitted,
        cluster_key="cluster",
        covariates="condition[T.B]",
        plot_credible=True,
    )
    np.testing.assert_array_equal(result.iloc[:, 0], [np.nan, -0.4, 0.5, np.nan])
    assert result.index.equals(cells.obs_names)
    assert cells.obs.columns.tolist() == ["cluster"]


def test_all_zero_node_effects_have_no_signed_legend(fitted):
    pytest.importorskip("ete4.treeview")
    fitted.uns["scCODA_params"]["node_df"]["Final Parameter"] = 0.0
    tree, style = plot_tasccoda_tree_effects(fitted, covariate="condition[T.B]")
    assert all(node.props["node_effect"] == 0 for node in tree.traverse())
    assert not style.legend


def test_tree_override_preserves_absent_leaf_and_alternative_order(fitted):
    source = tasccoda_tree_effect_data(
        fitted, covariate="condition[T.B]", tree="(X:40,(M:30)remove:4,T:20,B:10)root;"
    )
    assert source.index.tolist() == ["X", "T", "B", "M", "root"]
    assert np.isnan(source.loc["X", "Cell effect"])
    assert source.loc["M", "Cell effect"] == -0.4
    assert source.loc["B", "Distance"] == 10


def test_umap_returns_custom_cmap_and_saves_to_requested_path(fitted, tmp_path):
    pytest.importorskip("scanpy")
    plt = pytest.importorskip("matplotlib.pyplot")
    cells = ad.AnnData(
        np.ones((3, 1)),
        obs=pd.DataFrame({"cluster": ["T", "M", "B"]}, index=list("abc")),
    )
    cells.raw = cells.copy()
    cells.obsm["X_umap"] = np.array([[1.0, 0.0], [0.0, -0.1], [1.0, 2.0]])
    output = tmp_path / "effects.png"
    figure = plot_composition_effect_umap(
        cells,
        fitted,
        cluster_key="cluster",
        covariates="condition[T.B]",
        cmap="viridis",
        use_raw=True,
        save=output,
    )
    assert output.is_file()
    assert figure.axes[0].collections[0].cmap.name == "viridis"
    assert list(cells.obs.columns) == ["cluster"]
    plt.close(figure)
