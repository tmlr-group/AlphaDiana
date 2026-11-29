import pytest

pd = pytest.importorskip("pandas")

from alphadiana.analysis.cytokine_signatures import cytokine_gene_sets  # noqa: E402 - optional dependency guards must run first


def test_cytokine_filters_include_boundary_and_handle_biased_wells():
    data = pd.DataFrame(
        {
            "celltype": pd.Categorical(["A", "A", "A", "B"]),
            "cytokine": pd.Categorical(["first", "first", "other", "other"]),
            "gene": ["g1", "g2", "g3", "g4"],
            "log_fc": [1.0, 2.0, -1.0, -3.0],
            "adj_p_value": [0.01, 0.001, 0.01, 0.001],
            "well_biased": [False, True, False, False],
        }
    )
    assert cytokine_gene_sets(data, "A") == {"first": ["g1"]}
    assert cytokine_gene_sets(data, "A", direction="down") == {"other": ["g3"]}
    assert cytokine_gene_sets(data, "A", exclude_well_biased=False) == {
        "first": ["g1", "g2"]
    }
    with pytest.raises(ValueError, match="Unknown Human Cytokine Dictionary"):
        cytokine_gene_sets(data, "missing")
