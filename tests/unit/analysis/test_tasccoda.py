import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
pytest.importorskip("ete4")

from alphadiana.analysis.tasccoda import (  # noqa: E402 - optional dependency guards must run first
    credible_tasccoda_effects,
    fit_tasccoda,
    prepare_tasccoda,
    summarize_tasccoda,
    tasccoda_arviz,
    tasccoda_tree_from_dendrogram,
    tasccoda_tree_from_lineage,
    update_tasccoda_effects,
)


@pytest.fixture
def counts():
    return ad.AnnData(
        np.array([[20, 15, 25], [22, 16, 23], [18, 25, 20], [17, 29, 21]]),
        obs=pd.DataFrame(
            {"condition": pd.Categorical(["control", "control", "Drug/A", "Drug/A"])},
            index=["a", "b", "c", "d"],
        ),
        var=pd.DataFrame(
            {
                "lineage": ["L", "L", "M"],
                "subtype": ["B branch", "T branch", "M branch"],
            },
            index=pd.Index(["B", "T", "myeloid"], name="cell_type"),
        ),
    )


def test_prepare_keeps_cell_types_and_reference_ancestors(counts):
    pytest.importorskip("patsy")
    levels = ["lineage", "subtype", "cell_type"]
    tree = tasccoda_tree_from_lineage(counts.var, levels)
    original = tree.write(parser=1)
    prepared = prepare_tasccoda(
        counts, formula="condition", tree=tree, reference_cell_type="T"
    )
    assert tree.write(parser=1) == original
    params = prepared.uns["scCODA_params"]
    assert prepared.var_names.tolist() == ["B", "T", "myeloid"]
    assert params["node_names"] == ["lineage_L", "myeloid", "B", "T"]
    assert params["reference_nodes"] == ["T", "lineage_L"]
    assert params["reference_index"] == [3, 0]
    np.testing.assert_array_equal(
        params["ancestor_matrix"], [[1, 0, 1, 0], [1, 0, 0, 1], [0, 1, 0, 0]]
    )
    supplied = prepare_tasccoda(
        counts,
        formula="condition",
        tree=tree,
        reference_cell_type="T",
        node_leaves=[2, 3],
    )
    assert supplied.uns["scCODA_params"]["sslasso_pen_args"][
        "node_leaves"
    ].tolist() == [2, 3]
    with pytest.raises(ValueError, match="one positive leaf count"):
        prepare_tasccoda(
            counts,
            formula="condition",
            tree=tree,
            reference_cell_type="T",
            node_leaves=[2],
        )
    with pytest.raises(ValueError, match="leaves must include"):
        prepare_tasccoda(counts, formula="condition", tree="(B,T);")
    with pytest.raises(ValueError, match="unique name"):
        prepare_tasccoda(counts, formula="condition", tree="((B,T)T,myeloid);")


def test_fixed_lineage_can_contain_unused_cell_types(counts):
    pytest.importorskip("patsy")
    from ete4 import Tree

    distance = 0.1234567891234567
    prepared = prepare_tasccoda(
        counts,
        formula="condition",
        tree=f"((B:{distance},T,unused)lymphoid,myeloid);",
        reference_cell_type="T",
    )
    params = prepared.uns["scCODA_params"]
    extra_leaf = params["node_names"].index("unused")
    np.testing.assert_array_equal(params["ancestor_matrix"][:, extra_leaf], 0)
    restored = Tree(params["tree_newick"], parser=1)
    assert next(restored.search_nodes(name="B")).dist == distance


def test_scanpy_dendrogram_preserves_linkage_branch_order():
    tree = tasccoda_tree_from_dendrogram(
        {
            "linkage": np.array([[0, 1, 2, 2], [2, 3, 4, 3]]),
            "categories_ordered": ["B", "T", "M"],
        }
    )
    assert [(node.name, node.dist) for node in tree.descendants()] == [
        ("0", 1),
        ("M", 2),
        ("T", 1),
        ("B", 1),
    ]


def test_scanpy_display_order_and_numeric_leaf_names():
    tree = tasccoda_tree_from_dendrogram(
        {
            "linkage": np.array([[0, 2, 1, 2], [1, 3, 3, 3]]),
            "categories_ordered": ["1", "0", "2"],
            "categories_idx_ordered": [1, 0, 2],
        }
    )
    first_merge = next(node for node in tree.descendants() if not node.is_leaf)
    assert first_merge.name == "node_0"
    assert set(first_merge.leaf_names()) == {"0", "2"}


def test_fit_and_restore_node_tables_and_posterior(counts, tmp_path):
    pytest.importorskip("patsy")
    pytest.importorskip("arviz")
    pytest.importorskip("numpyro")
    prepared = prepare_tasccoda(
        counts,
        formula="condition",
        lineage_levels=["lineage", "cell_type"],
        reference_cell_type="T",
    )
    fitted = fit_tasccoda(prepared, num_samples=35, num_warmup=30, seed=8)
    assert "samples" not in prepared.uns["scCODA_params"]["mcmc"]
    intercepts, _, _ = update_tasccoda_effects(fitted, ci_kind="eti", ci_prob=0.8)
    assert intercepts.index.name == "Cell Type"
    assert "ETI 80% lower" in fitted.uns["scCODA_params"]["node_df"]

    with ad.settings.override(allow_write_nullable_strings=True):
        fitted.write_h5ad(tmp_path / "composition.h5ad")
    restored = ad.read_h5ad(tmp_path / "composition.h5ad")
    expected = summarize_tasccoda(fitted, hdi_prob=0.8)
    actual = summarize_tasccoda(restored, hdi_prob=0.8)
    for before, after in zip(expected, actual, strict=True):
        pd.testing.assert_frame_equal(before, after, check_exact=True)
    pd.testing.assert_series_equal(
        credible_tasccoda_effects(fitted), credible_tasccoda_effects(restored)
    )
    archive = tasccoda_arviz(restored, num_prior_samples=0, posterior_predictive=False)
    np.testing.assert_array_equal(
        archive.posterior["b_tilde"].sel(node=["T", "lineage_L"]), 0
    )
    with pytest.raises(ValueError, match="retain their prepared order"):
        credible_tasccoda_effects(restored[:, ::-1])


def test_legacy_toytree_uses_named_nodes_and_stable_composition_axes(counts):
    toytree = pytest.importorskip("toytree")
    pytest.importorskip("patsy")
    name = "((B:0.25,T:0.5)adaptive:0.75,myeloid:1)root:0;"
    params = {"formula": "condition", "reference_cell_type": "B"}
    expected = prepare_tasccoda(counts, tree=name, **params)
    actual = prepare_tasccoda(counts, tree=toytree.tree(name), **params)
    assert actual.var_names.equals(expected.var_names)
    old = expected.uns["scCODA_params"]
    new = actual.uns["scCODA_params"]
    assert new["tree_newick"] == old["tree_newick"]
    np.testing.assert_array_equal(new["ancestor_matrix"], old["ancestor_matrix"])
    assert new["reference_nodes"] == old["reference_nodes"]
