import pytest

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")
pytest.importorskip("statsmodels")

from alphadiana.analysis.drug_annotations import (  # noqa: E402 - optional dependency guards must run first
    annotate_drug_genes,
    annotate_mechanism_of_action,
    lookup_drug_annotations,
)


def test_drug_annotation_preserves_feature_order_and_copy(tmp_path):
    path = tmp_path / "dgidb.tsv"
    path.write_text(
        "drug_claim_name\tgene_claim_name\n234\tg1\n001\tg1\n001\tg1\n",
        encoding="utf-8",
    )
    data = ad.AnnData(var=pd.DataFrame(index=["g2", "g1", "g1"]))
    annotated = annotate_drug_genes(data, source="dgidb", path=path, copy=True)
    assert annotated.var_names.tolist() == ["g2", "g1", "g1"]
    assert annotated.var["compounds"].tolist() == ["", "001|234", "001|234"]
    assert "compounds" not in data.var
    hits = lookup_drug_annotations(["g1", "g2", "g1"], source="dgidb", path=path)
    assert hits.tolist() == [True, False, True]
    compounds = lookup_drug_annotations(
        ["001", "1"], source="dgidb", kind="compound", path=path
    )
    assert compounds.tolist() == [True, False]


def test_moa_matches_case_insensitively_and_masks_unconfirmed_targets(tmp_path):
    path = tmp_path / "clue.txt"
    path.write_text(
        "# header\n" * 9
        + "pert_iname\tmoa\ttarget\n"
        + "drug-a\tmechanism A\ttarget1|target2\n"
        + "drug-b\tmechanism B\t\n",
        encoding="utf-8",
    )
    data = ad.AnnData(
        obs=pd.DataFrame(
            {
                "perturbation": ["Drug-A", "DRUG-A", "drug-b", "unknown"],
                "target": ["target2", "other", None, "target1"],
                "pert_iname": ["retained"] * 4,
                "pert_iname_fromMeta": ["retained also"] * 4,
            },
            index=["c", "b", "a", "d"],
        )
    )
    annotated = annotate_mechanism_of_action(
        data, target="target", path=path, copy=True
    )
    assert annotated.obs_names.tolist() == ["c", "b", "a", "d"]
    assert annotated.obs["moa"].iloc[0] == "mechanism A"
    assert annotated.obs["moa"].iloc[1:].isna().all()
    assert annotated.obs["target_fromMeta"].iloc[0] == "target1|target2"
    assert annotated.obs["target"].tolist()[:2] == ["target2", "other"]
    for column in ("pert_iname", "pert_iname_fromMeta"):
        pd.testing.assert_series_equal(annotated.obs[column], data.obs[column])
    assert "moa" not in data.obs
    with pytest.raises(ValueError, match="No CLUE perturbagen matches"):
        annotate_mechanism_of_action(data[["d"]].copy(), path=path)
