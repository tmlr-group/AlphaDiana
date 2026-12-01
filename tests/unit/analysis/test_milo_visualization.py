import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("numba", reason="MiLO profile requires alphadiana-bio[bio-statistics]")

from alphadiana.analysis import milo_visualization as milo  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def neighborhood_data():
    cells = ad.AnnData(obs=pd.DataFrame(index=list("abcd")))
    cells.obs["cell_type"] = pd.Categorical(["A", "B", "B", "B"], categories=["A", "B"])
    cells.obs["depth"] = np.array([1, 3, 5, 7], dtype=np.float32)
    cells.obs["nhood_ixs_refined"] = [1, 0, 1, 1]
    cells.obsm["X_umap"] = np.arange(8).reshape(4, 2)
    cells.obsm["nhoods"] = sparse.csr_matrix(
        [[1, 0, 0], [1, 1, 0], [0, 1, 1], [0, 0, 1]], dtype=np.float32
    )
    samples = ad.AnnData(sparse.csr_matrix([[2, 1, 0], [0, 1, 2]]))
    samples.obs_names = ["sample-a", "sample-b"]
    samples.obs["condition"] = ["control", "treated"]
    samples.uns["sample_col"] = "sample"
    samples.var["index_cell"] = list("acd")
    samples.var["logFC"] = [2.0, -1.5, 0.3]
    samples.var["SpatialFDR"] = [0.1, 0.05, 0.08]
    return cells, samples


def test_annotations_match_neighborhoods_and_keep_input_dtypes(neighborhood_data):
    cells, samples = neighborhood_data
    fractions = milo.annotate_milo_neighborhoods(cells, samples, annotation="cell_type")
    np.testing.assert_array_equal(fractions.to_numpy(), [[0.5, 0.5], [0, 1], [0, 1]])
    assert samples.var["nhood_annotation"].tolist() == ["A", "B", "B"]
    averaged = milo.annotate_milo_neighborhoods_continuous(
        cells, samples, annotation="depth"
    )
    np.testing.assert_array_equal(
        averaged.to_numpy(), np.array([2, 4, 6], dtype=np.float32)
    )
    assert averaged.dtype == np.float32


def test_graph_uses_center_positions_and_keeps_spatial_threshold_boundary(
    neighborhood_data,
):
    cells, samples = neighborhood_data
    milo.build_milo_neighborhood_graph(cells, samples)
    np.testing.assert_array_equal(
        samples.varm["X_milo_graph"], [[0, 1], [4, 5], [6, 7]]
    )
    np.testing.assert_array_equal(
        samples.varp["nhood_connectivities"].toarray(),
        [[0, 1, 0], [1, 0, 1], [0, 1, 0]],
    )
    plot_data = milo.milo_abundance_plot_data(samples, min_logfc=0.5)
    assert plot_data.obs_names.tolist() == ["2", "1", "0"]
    np.testing.assert_array_equal(plot_data.obs["graph_color"], [np.nan, -1.5, 2.0])
    assert "graph_color" not in samples.var


def test_count_plot_data_follows_requested_neighborhood_and_sample_order(
    neighborhood_data,
):
    _, samples = neighborhood_data
    table = milo.milo_count_plot_data(
        samples, condition="condition", subset_neighborhoods=["2", "0"]
    )
    assert table["sample_id"].tolist() == [
        "sample-a",
        "sample-a",
        "sample-b",
        "sample-b",
    ]
    assert table["condition"].tolist() == ["control", "control", "treated", "treated"]
    assert table["n_cells"].tolist() == [0, 2, 2, 0]
    np.testing.assert_array_equal(table["log_n_cells"], np.log1p([0, 2, 2, 0]))


def test_named_embedding_and_metadata_use_distinct_output_axes(neighborhood_data):
    cells, samples = neighborhood_data
    cells.obsm["named"] = pd.DataFrame(cells.obsm["X_umap"], index=cells.obs_names)
    milo.build_milo_neighborhood_graph(cells, samples, basis="named")
    np.testing.assert_array_equal(
        samples.varm["X_milo_graph"], [[0, 1], [4, 5], [6, 7]]
    )
    samples.obs["n_cells"] = ["control", "treated"]
    table = milo.milo_count_plot_data(samples, condition="n_cells")
    assert table["n_cells"].tolist() == [2, 1, 0, 0, 1, 2]
    assert table["condition"].tolist() == ["control"] * 3 + ["treated"] * 3


def test_graph_plot_uses_supplied_axes(neighborhood_data):
    sc = pytest.importorskip("scanpy")
    if not hasattr(sc.pl, "legacy"):
        pytest.skip("Milo plotting requires Scanpy's legacy embedding entry point")
    plt = pytest.importorskip("matplotlib.pyplot")
    cells, samples = neighborhood_data
    milo.build_milo_neighborhood_graph(cells, samples)
    milo.annotate_milo_neighborhoods(cells, samples, annotation="cell_type")
    figure, (left, right) = plt.subplots(ncols=2)
    try:
        assert (
            milo.plot_milo_abundance_graph(samples, ax=left, plot_edges=True) is figure
        )
        assert milo.plot_milo_annotation_graph(samples, ax=right) is figure
        assert left.get_title() == "DA log-Fold Change"
        assert right.get_title() == "nhood_annotation"
    finally:
        plt.close(figure)


def test_cell_membership_plot_keeps_original_labels(neighborhood_data, tmp_path):
    sc = pytest.importorskip("scanpy")
    if not hasattr(sc.pl, "legacy"):
        pytest.skip("Milo plotting requires Scanpy's legacy embedding entry point")
    plt = pytest.importorskip("matplotlib.pyplot")
    cells, _ = neighborhood_data
    cells.obs["Nhood"] = "existing"
    cells.raw = cells.copy()
    figure, ax = plt.subplots()
    try:
        assert milo.plot_milo_neighborhood(cells, 1, ax=ax, sort_order=False) is figure
        assert ax.get_title() == "Nhood1"
        np.testing.assert_array_equal(ax.collections[0].get_array(), [0, 1, 1, 0])
        np.testing.assert_array_equal(
            ax.collections[0].get_offsets(), cells.obsm["X_umap"]
        )
        assert cells.obs["Nhood"].tolist() == ["existing"] * 4
        output = tmp_path / "membership.png"
        standalone = milo.plot_milo_neighborhood(cells, 0, use_raw=True, save=output)
        assert output.is_file()
        plt.close(standalone)
        with pytest.raises(IndexError):
            milo.plot_milo_neighborhood(cells, 3)
    finally:
        plt.close(figure)
