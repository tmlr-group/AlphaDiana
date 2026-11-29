import json

import pytest

ad = pytest.importorskip("anndata")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("scanpy")
pytest.importorskip("leidenalg")


@pytest.fixture
def embedded_cells():
    labels = pd.Categorical(["c", "b", "a"] * 30, categories=["b", "c", "a"], ordered=True)
    index = [f"cell-{i:02d}" for i in reversed(range(len(labels)))]
    positions = np.array([[0, 0], [4, 3], [9, 10]], dtype=np.float32)
    embedding = positions[labels.codes] + np.random.default_rng(32).normal(0, 0.1, (len(labels), 2))
    return ad.AnnData(obs=pd.DataFrame({"celltype": labels}, index=index), obsm={"X_emb": embedding})


def test_saved_embedding_report_retains_axes_and_reopens_without_input(embedded_cells, tmp_path):
    from alphadiana.analysis.cell_embedding import measure_embedding_clusters
    from alphadiana.workflows.biollm_clustering import (
        render_clustering_report,
        run_clustering_report,
    )

    source = tmp_path / "in.h5ad"
    output = tmp_path / "report"
    palette = ["#77ab43", "#346eb5", "#ec8881"]
    embedded_cells.uns["celltype_colors"] = palette
    embedded_cells.write_h5ad(source)
    manifest = run_clustering_report(source, output, label_key="celltype")
    report = json.loads(manifest.read_text())
    assert report["cell_count"] == embedded_cells.n_obs
    saved = ad.read_h5ad(output / "cells.h5ad")
    assert saved.obs_names.equals(embedded_cells.obs_names)
    pd.testing.assert_series_equal(saved.obs.celltype, embedded_cells.obs.celltype)
    np.testing.assert_array_equal(saved.uns["celltype_colors"], palette)
    np.testing.assert_array_equal(saved.obsm["X_emb"], embedded_cells.obsm["X_emb"])
    assert saved.obsm["X_umap"].shape == (embedded_cells.n_obs, 2)
    assert report["scores"] == measure_embedding_clusters(saved, label_key="celltype")
    assert (output / "cluster_umap.pdf").read_bytes().startswith(b"%PDF-")
    source.unlink()
    reopened = tmp_path / "reopened.pdf"
    render_clustering_report(manifest, reopened)
    assert reopened.read_bytes().startswith(b"%PDF-")
    saved.obsm["X_umap"] += 1
    saved.write_h5ad(output / "cells.h5ad")
    with pytest.raises(ValueError, match="H5AD hash"):
        render_clustering_report(manifest, tmp_path / "mixed.pdf")


def test_saved_embedding_validates_labels_before_clustering(embedded_cells):
    from alphadiana.workflows.biollm_clustering import cluster_embedding

    with pytest.raises(ValueError, match="other than 'leiden'"):
        cluster_embedding(embedded_cells, label_key="leiden")
    embedded_cells.obs.loc[embedded_cells.obs_names[0], "celltype"] = None
    with pytest.raises(ValueError, match="complete labels"):
        cluster_embedding(embedded_cells, label_key="celltype")
    assert "leiden" not in embedded_cells.obs
