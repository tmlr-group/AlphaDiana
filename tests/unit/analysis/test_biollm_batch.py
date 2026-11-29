"""Regression tests for separate historical BioLLM ASW report recipes."""

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
anndata = pytest.importorskip("anndata")

from alphadiana.analysis.biollm_batch import compare_legacy_asw, measure_legacy_asw  # noqa: E402 - optional dependency guards must run first
from alphadiana.workflows.biollm_batch import main  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def cells():
    obs = pd.DataFrame(
        {
            "CellType": pd.Categorical(["a", "a", "b", "b"]),
            "batch": pd.Categorical(["a", "b", "a", "b"]),
        },
        index=["c1", "c2", "c3", "c4"],
    )
    embedding = np.array([[np.nan, 0.0], [0.0, 0.0], [5.0, 5.0], [5.0, 5.0]])
    return anndata.AnnData(obs=obs, obsm={"embedding": embedding})


def test_asw_preserves_nan_rule_scaling_and_label_selection(cells):
    from sklearn.metrics import silhouette_score

    models = {"model": "embedding"}
    cell_type = measure_legacy_asw(cells, dataset="cells", model_embeddings=models)
    batch = measure_legacy_asw(
        cells, dataset="cells", model_embeddings=models, label_key="batch"
    )
    assert np.isnan(cells.obsm["embedding"][0, 0])
    assert cell_type.loc[0, "raw_asw"] == cell_type.loc[0, "aws"] == 1.0
    raw = silhouette_score(np.nan_to_num(cells.obsm["embedding"]), [0, 1, 0, 1])
    assert batch.loc[0, "raw_asw"] == raw
    assert batch.loc[0, "aws"] == (raw + 1) / 2

    wide = compare_legacy_asw(cell_type, batch)
    assert list(wide.columns) == ["aws_celltype_cells", "aws_batch_cells"]
    assert wide.loc["Metric Type"].tolist() == ["aws_celltype", "aws_batch"]
    assert wide.loc["model"].tolist() == [1.0, (raw + 1) / 2]

    cells.obs["CellType"] = pd.Categorical(["a"] * cells.n_obs)
    with pytest.raises(ValueError, match="Number of labels is 1"):
        measure_legacy_asw(cells, dataset="cells", model_embeddings=models)


def test_legacy_asw_report_reopens_from_csv(cells, tmp_path):
    pytest.importorskip("matplotlib")
    pytest.importorskip("plottable")
    source = tmp_path / "input.h5ad"
    cells.write_h5ad(source)
    cell_type, batch = tmp_path / "cell_type.csv", tmp_path / "batch.csv"
    asw_args = ["--dataset", "NA", "--model", "001", "embedding"]
    main(["legacy-asw", str(source), str(cell_type), *asw_args])
    main(["legacy-asw", str(source), str(batch), *asw_args, "--label-key", "batch"])
    source.unlink()
    polar, table = tmp_path / "polar.svg", tmp_path / "table.svg"
    main(["plot-asw", str(cell_type), str(polar)])
    main(
        [
            "compare-asw",
            str(cell_type),
            str(batch),
            str(tmp_path / "comparison.csv"),
            "--plot",
            str(table),
        ]
    )
    assert "NA" in polar.read_text(encoding="utf-8")
    assert "aws_celltype_NA" in table.read_text(encoding="utf-8")
