from zipfile import ZipFile

import pytest

pd = pytest.importorskip("pandas")

from alphadiana.analysis.drug_interactions import (  # noqa: E402 - optional dependency guards must run first
    load_drug_interactions,
    load_interaction_gene_sets,
)


def test_dgidb_preserves_rows_and_groups_in_source_order(tmp_path):
    path = tmp_path / "dgidb.tsv"
    path.write_text(
        "drug_claim_name\tgene_claim_name\tinteraction_type\tinteraction_score\n"
        "a\tg2\tinhibitor\t1.25\n"
        "a\tg1\tinhibitor\t2.5\n"
        "a\tg2\tinhibitor\t1.25\n"
        "a\tg3\t\t\n"
        "a\t\t\t\n",
        encoding="utf-8",
    )
    table = load_drug_interactions("dgidb", path)
    assert table["gene_claim_name"].dropna().tolist() == ["g2", "g1", "g2", "g3"]
    assert pd.isna(table.loc[4, "gene_claim_name"])
    assert pd.isna(table.loc[3, "interaction_type"])
    assert load_interaction_gene_sets("dgidb", path=path) == {
        "Unknown/Other": {"a": ["g3"]},
        "inhibitor": {"a": ["g2", "g1", "g2"]},
    }
    by_gene = load_interaction_gene_sets(
        "dgidb", path=path, category_name="gene_claim_name"
    )
    assert by_gene["Unknown/Other"] == {"a": []}
    by_score = load_interaction_gene_sets(
        "dgidb", path=path, category_name="interaction_score"
    )
    assert by_score == {
        "1.25": {"a": ["g2", "g2"]},
        "2.5": {"a": ["g1"]},
        "Unknown/Other": {"a": ["g3"]},
    }
    with pytest.raises(ValueError, match="missing.*dgidb"):
        load_interaction_gene_sets("dgidb", path=path, category_name="missing")


def test_pharmgkb_defaults_to_type_and_filters_relationships(tmp_path):
    path = tmp_path / "relationships.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "relationships.tsv",
            "Entity1_id\tEntity1_name\tEntity1_type\tEntity2_id\tEntity2_name\t"
            "Entity2_type\tAssociation\tEvidence\n"
            "1\tg1\tGene\t2\ta\tChemical\tassociated\t\n"
            "1\tg1\tGene\t3\tb\tDisease\tassociated\tclinical\n"
            "1\tg1\tGene\t4\tc\tChemical\tnot associated\tclinical\n"
            "2\ta\tChemical\t1\tg1\tGene\tassociated\tclinical\n",
        )
    assert load_interaction_gene_sets("pharmgkb", path=path) == {
        "Chemical": {"a": ["g1"]},
        "Disease": {"b": ["g1"]},
    }
    assert load_interaction_gene_sets(
        "pharmgkb", path=path, category_name="Evidence"
    ) == {
        "Unknown/Other": {"a": ["g1"]},
        "clinical": {"b": ["g1"]},
    }
