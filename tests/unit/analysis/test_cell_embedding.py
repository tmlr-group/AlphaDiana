import pytest

ad = pytest.importorskip("anndata")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")


@pytest.fixture
def clustered_cells():
    points = np.array([[0, 0], [0, 1], [1, 0], [4, 3], [4, 4], [5, 3], [9, 10], [10, 9], [9, 9]])
    return ad.AnnData(
        np.zeros((len(points), 1)),
        obs=pd.DataFrame(
            {
                "leiden": pd.Categorical(["4"] * 3 + ["6"] * 3 + ["8"] * 3),
                "celltype": pd.Categorical(["a", "a", "b", "b", "b", "b", "c", "c", "c"]),
            },
            index=[f"cell-{i}" for i in range(len(points))],
        ),
        obsm={"X_emb": points},
    )


def test_measure_embedding_clusters_preserves_biollm_scores(clustered_cells):
    from alphadiana.analysis.cell_embedding import measure_embedding_clusters

    # Recorded with the pinned BioLLM cluster_metrics on this fixture.
    expected = {
        "silhouette": 0.8014129466097625,
        "ch_index": 186.0,
        "db_index": 0.2302377506183694,
        "ari": 0.6428571428571429,
        "nmi": 0.786013103263073,
        "ami": 0.6917422851154033,
    }
    original = clustered_cells.copy()
    assert measure_embedding_clusters(clustered_cells, label_key="celltype") == pytest.approx(expected)
    assert measure_embedding_clusters(clustered_cells[::-1], label_key="celltype") == pytest.approx(expected)
    pd.testing.assert_frame_equal(clustered_cells.obs, original.obs)
    np.testing.assert_array_equal(clustered_cells.obsm["X_emb"], original.obsm["X_emb"])


@pytest.mark.parametrize("key", ["leiden", "celltype"])
def test_measure_embedding_clusters_rejects_missing_labels(clustered_cells, key):
    from alphadiana.analysis.cell_embedding import measure_embedding_clusters

    clustered_cells.obs.loc["cell-0", key] = None
    with pytest.raises(ValueError, match="must contain complete labels"):
        measure_embedding_clusters(clustered_cells, label_key="celltype")


def test_measure_embedding_clusters_rejects_one_cluster(clustered_cells):
    from alphadiana.analysis.cell_embedding import measure_embedding_clusters

    clustered_cells.obs["leiden"] = "0"
    with pytest.raises(ValueError, match="Number of labels"):
        measure_embedding_clusters(clustered_cells, label_key="celltype")
