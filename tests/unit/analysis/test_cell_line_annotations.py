import numpy as np
import pytest

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")

from alphadiana.analysis.cell_line_annotations import (  # noqa: E402 - optional dependency guards must run first
    annotate_cell_lines,
    annotate_gdsc_response,
    annotate_prism_response,
    correlate_cell_line_profiles,
)


def test_cell_line_join_preserves_order_and_existing_annotations(tmp_path):
    source = tmp_path / "depmap.csv"
    source.write_text("ModelID,CellLineName,Age\nA,alpha,18\nB,beta,30\n")
    obs = pd.DataFrame(
        {"DepMap_ID": ["B", "new", "B", "A"], "Age": [1, 2, 3, 4]},
        index=["x", "y", "z", "a"],
    )
    data = ad.AnnData(obs=obs)
    columns = ["ModelID", "cell_line_name", "Age"]
    result = annotate_cell_lines(data, fetch=columns, path=source, copy=True)
    pd.testing.assert_frame_equal(data.obs, obs)
    assert columns == ["ModelID", "cell_line_name", "Age"]
    assert result.obs_names.tolist() == ["x", "y", "z", "a"]
    assert result.obs["cell_line_name"].fillna("NA").tolist() == [
        "beta",
        "NA",
        "beta",
        "alpha",
    ]
    assert result.obs["Age"].tolist() == [1, 2, 3, 4]


def test_response_join_keeps_original_drug_labels_and_preserves_repeated_pairs(
    tmp_path,
):
    gdsc = tmp_path / "gdsc.csv"
    gdsc.write_text(",cell_line_name,drug_name,ln_ic50,auc\n0,A,drug,1.0,0.3\n")
    prism = tmp_path / "prism.csv"
    prism.write_text(
        "broad_id,depmap_id,name,ic50,ec50,auc\n"
        "drug-a,A,drug,2.0,4.0,0.4\n"
        "drug-b,A,drug,6.0,8.0,0.6\n"
        "unused,,drug,600.0,800.0,0.8\n"
    )
    data = ad.AnnData(
        obs=pd.DataFrame(
            {
                "other": [1, 2, 3, 4],
                "p": ["drug", "DRUG", "drug", "unknown"],
                "q": ["A"] * 4,
            },
            index=["x", "y", "z", "a"],
        )
    )
    result = annotate_gdsc_response(
        data, query_id="q", query_perturbation="p", path=gdsc, copy=True
    )
    assert result.obs.columns.tolist() == [
        "q",
        "p",
        "other",
        "ln_ic50_gdsc",
        "auc_gdsc",
    ]
    np.testing.assert_array_equal(
        result.obs["ln_ic50_gdsc"], [1.0, np.nan, 1.0, np.nan]
    )
    result = annotate_prism_response(
        data, query_id="q", query_perturbation="p", path=prism, copy=True
    )
    assert result.obs.columns.tolist() == [
        "q",
        "other",
        "p",
        "ic50_prism",
        "ec50_prism",
        "auc_prism",
    ]
    assert result.obs["p"].tolist() == data.obs["p"].tolist()
    np.testing.assert_array_equal(result.obs["ic50_prism"], [4.0, 4.0, 4.0, np.nan])


def test_correlation_preserves_matched_and_missing_line_axes():
    data = ad.AnnData(
        X=np.array([[3.0, 2.0, 1.0], [1.0, 6.0, 2.0], [0.0, 2.0, 3.0]]),
        obs=pd.DataFrame({"DepMap_ID": ["q", "r", "s"]}, index=["a", "b", "c"]),
    )
    data.obsm["bulk_rna_broad"] = pd.DataFrame(
        [[1.0, 2.0, 4.0], [np.nan] * 3, [2.0, 4.0, 6.0]],
        index=data.obs_names,
        columns=data.var_names,
    )
    matched, pval, missing, missing_pval = correlate_cell_line_profiles(data)
    assert matched.index.tolist() == pval.index.tolist() == ["q", "s"]
    assert missing.index.tolist() == missing_pval.index.tolist() == ["r"]
    assert matched.columns.tolist() == missing.columns.tolist() == ["q", "s"]
    assert matched.loc["q", "s"] == pytest.approx(-1.0)
    data.obsm["bulk_rna_broad"] = data.obsm["bulk_rna_broad"].iloc[:, ::-1]
    with pytest.raises(ValueError, match="feature order"):
        correlate_cell_line_profiles(data)
