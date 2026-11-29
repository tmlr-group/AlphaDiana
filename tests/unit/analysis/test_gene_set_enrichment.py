import sys
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
stats = pytest.importorskip("scipy.stats")
multitest = pytest.importorskip("statsmodels.stats.multitest")

from alphadiana.analysis.gene_set_enrichment import (  # noqa: E402 - optional dependency guards must run first
    gene_set_enrichment,
    gene_set_overrepresentation,
    plot_gene_set_enrichment,
)


@pytest.fixture
def marker_data():
    data = ad.AnnData(np.zeros((2, 8)), var=pd.DataFrame(index=list("ABCDEFGH")))
    data.uns["rank_genes_groups"] = {
        "names": np.rec.fromarrays(
            [list("ABCDE"), list("EDCBA")], names=["one", "two"]
        ),
        "scores": np.rec.fromarrays(
            [[3, -3, 0, 2, -2], [7, 3, -2, -3, 1]], names=["one", "two"]
        ),
        "pvals_adj": np.rec.fromarrays(
            [[0.001, 0.04, 0.01, 0.05, 0.9], [0.001, 0.04, 0.01, 0.049, 0.7]],
            names=["one", "two"],
        ),
    }
    return data


@pytest.mark.parametrize(
    "direction, expected",
    [
        ("up", {"one": {"A"}, "two": {"D", "E"}}),
        ("down", {"one": {"B"}, "two": {"B", "C"}}),
        ("both", {"one": {"A", "B", "C"}, "two": {"B", "C", "D", "E"}}),
    ],
)
@pytest.mark.parametrize("correction", ["benjamini-hochberg", "bonferroni"])
def test_overrepresentation_uses_measured_universe_and_corrects_each_cluster(
    marker_data, direction, expected, correction
):
    gene_sets = {
        "overlap": ["A", "B", "B", "Z"],
        "outside": ["R"],
        "other": ["C", "D", "E"],
    }
    result = gene_set_overrepresentation(
        marker_data, gene_sets=gene_sets, direction=direction, corr_method=correction
    )
    assert list(result) == ["one", "two"]
    for cluster, markers in expected.items():
        tested_sets = [{"A", "B"}, {"C", "D", "E"}]
        intersections = [len(markers & members) for members in tested_sets]
        pvalues = stats.hypergeom.sf(
            np.array(intersections) - 1, 8, len(markers), [2, 3]
        )
        adjusted = (
            multitest.multipletests(pvalues, method="fdr_bh")[1]
            if correction == "benjamini-hochberg"
            else np.minimum(pvalues * 2, 1.0)
        )
        reference = pd.DataFrame(
            {
                "intersection": intersections,
                "gene_group": [2, 3],
                "markers": len(markers),
                "universe": 8,
                "pvals": pvalues,
                "pvals_adj": adjusted,
            },
            index=["overlap", "other"],
        ).sort_values("pvals_adj")
        pd.testing.assert_frame_equal(result[cluster], reference, check_exact=True)


def test_nested_selection_uses_first_definition_for_duplicate_names(marker_data):
    gene_sets = {
        "first": {"shared": ["A"]},
        "second": {"shared": ["B", "C"], "other": ["D"]},
        "omitted": {"omitted": ["C"]},
    }
    result = gene_set_overrepresentation(
        marker_data, gene_sets=gene_sets, nested=True, categories=["second", "first"]
    )
    assert set(result["one"].index) == {"shared", "other"}
    assert result["one"].loc["shared", "gene_group"] == 2
    assert result["one"].loc["shared", "intersection"] == 2


@pytest.mark.parametrize("correction", ["benjamini-hochberg", "bonferroni"])
def test_nonoverlapping_sets_return_typed_empty_tables(marker_data, correction):
    result = gene_set_overrepresentation(
        marker_data, gene_sets={"absent": ["Z"]}, corr_method=correction
    )
    expected = pd.DataFrame(
        {
            "intersection": np.array([], dtype=np.int64),
            "gene_group": np.array([], dtype=np.int64),
            "markers": np.array([], dtype=np.int64),
            "universe": np.array([], dtype=np.int64),
            "pvals": np.array([], dtype=np.float64),
            "pvals_adj": np.array([], dtype=np.float64),
        },
        index=[],
    )
    assert list(result) == ["one", "two"]
    for table in result.values():
        pd.testing.assert_frame_equal(table, expected)


def test_rejects_significant_markers_from_a_wider_feature_axis(marker_data):
    measured = marker_data[:, ["A", "B"]].copy()
    with pytest.raises(
        ValueError,
        match="Significant markers for cluster 'one' lie outside adata.var_names",
    ):
        gene_set_overrepresentation(measured, gene_sets={"measured": ["A"]})


def test_rejects_saved_raw_ranks_from_mismatched_background(marker_data):
    marker_data.raw = marker_data
    marker_data.uns["rank_genes_groups"]["params"] = {"use_raw": True}
    measured = marker_data[:, ["A", "B", "C", "D", "E"]].copy()
    with pytest.raises(ValueError, match="different gene universe in adata.raw"):
        gene_set_overrepresentation(measured, gene_sets={"measured": ["A"]})


@pytest.mark.parametrize("absolute", [False, True])
def test_ranked_enrichment_preserves_signature_and_selected_sets(
    marker_data, monkeypatch, absolute
):
    sets = {
        "first": {"shared": ["X", "Y"]},
        "second": {"shared": ["A", "A", "Z"], "small": ("B",)},
    }
    calls = []

    def gsea(signature, targets):
        calls.append((signature, targets))
        return pd.DataFrame({"nes": [1.2]}, index=["shared"])

    monkeypatch.setitem(sys.modules, "blitzgsea", SimpleNamespace(gsea=gsea))
    tables = gene_set_enrichment(
        marker_data,
        gene_sets=sets,
        nested=True,
        categories=["second", "first"],
        absolute=absolute,
        key_added="gsea",
    )
    assert list(tables) == ["one", "two"]
    stored = marker_data.uns["gsea"]
    sets["second"]["shared"].append("later")
    assert stored["targets"] == {"shared": ["A", "A", "Z"], "small": ["B"]}
    signature = pd.DataFrame({"0": list("ABCDE"), "1": [3, -3, 0, 2, -2]})
    if absolute:
        signature = signature.assign(**{"1": [3, 3, 0, 2, 2]}).sort_values(
            "1", ascending=False
        )
    pd.testing.assert_frame_equal(calls[0][0], signature)
    assert stored["scores"]["one"] is calls[0][0]


def test_plot_uses_stored_signature_and_available_sets(marker_data, monkeypatch):
    captions = []
    figure = SimpleNamespace(suptitle=captions.append)
    calls = []

    def top_table(signature, targets, result, **options):
        calls.append((signature, targets, result, options))
        return figure

    monkeypatch.setitem(
        sys.modules,
        "blitzgsea",
        SimpleNamespace(plot=SimpleNamespace(top_table=top_table)),
    )
    signature = pd.DataFrame({"0": list("ABCDE"), "1": [3, -3, 0, 2, -2]})
    targets = {"shared": ["A"]}
    marker_data.uns["gsea"] = {"scores": {"one": signature}, "targets": targets}
    table = pd.DataFrame({"nes": [1.2]}, index=["shared"])
    figures = plot_gene_set_enrichment(
        marker_data, {"one": table, "two": table.iloc[:0]}, key="gsea"
    )
    assert figures == {"one": figure}
    assert captions == ["one"]
    assert len(calls) == 1
    assert calls[0][0] is signature
    assert calls[0][1] is targets
    assert calls[0][2] is table
    assert calls[0][3] == {"n": 1, "interactive_plot": False}


def test_default_targets_roundtrip_and_keep_full_names(
    marker_data, monkeypatch, tmp_path
):
    from alphadiana.analysis import gene_set_enrichment as module

    source = tmp_path / "chembl.json"
    source.write_text('{"one":{"Drug/A":["A"],"Drug%2FA":["B"]},"two":{"other":["C"]}}')
    catalog = module.load_chembl_gene_sets(source)
    monkeypatch.setattr(module, "load_chembl_gene_sets", lambda: catalog)
    expected = catalog["one"]
    table = pd.DataFrame({"nes": [1.2, 0.1]}, index=list(expected))

    def gsea(signature, targets):
        assert targets == expected
        return table

    def top_table(signature, targets, result, **options):
        assert {name: list(members) for name, members in targets.items()} == expected
        pd.testing.assert_frame_equal(result, table)
        return SimpleNamespace(suptitle=lambda title: None)

    monkeypatch.setitem(
        sys.modules,
        "blitzgsea",
        SimpleNamespace(gsea=gsea, plot=SimpleNamespace(top_table=top_table)),
    )
    overrepresented = gene_set_overrepresentation(marker_data, categories="one")
    assert set(overrepresented["one"].index) == set(expected)
    for column in ("names", "scores", "pvals_adj"):
        marker_data.uns["rank_genes_groups"][column].dtype.names = ("one/two", "two")
    result = gene_set_enrichment(marker_data, categories="one")
    marker_data.write_h5ad(tmp_path / "gsea.h5ad")
    loaded = ad.read_h5ad(tmp_path / "gsea.h5ad")
    figures = plot_gene_set_enrichment(loaded, result)
    assert set(figures) == {"one/two", "two"}
