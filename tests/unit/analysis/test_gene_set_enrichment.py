import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
stats = pytest.importorskip("scipy.stats")
multitest = pytest.importorskip("statsmodels.stats.multitest")

from alphadiana.analysis.gene_set_enrichment import gene_set_overrepresentation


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
