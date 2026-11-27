import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
sm = pytest.importorskip("statsmodels.api")
pytest.importorskip("formulaic_contrasts")
pytest.importorskip("scanpy")

from alphadiana.analysis.milo_abundance import count_milo_neighborhoods  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.milo_expression import fit_milo_neighborhood_expression  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.milo_visualization import milo_expression_plot_data  # noqa: E402 - optional dependency guards must run first


@pytest.fixture
def cells():
    expression = np.array(
        [
            [1, 8, 0],
            [2, 6, 0],
            [3, 9, 0],
            [2, 6, 0],
            [9, 7, 0],
            [10, 8, 0],
            [10, 6, 0],
            [11, 7, 0],
        ]
    )
    data = ad.AnnData(
        np.zeros_like(expression),
        obs=pd.DataFrame(
            {
                "sample": pd.Categorical(np.repeat(["s1", "s2", "s3", "s4"], 2)),
                "condition": pd.Categorical(np.repeat(["A", "B"], 4)),
                "nhood_ixs_refined": [1, 1, 1, 0, 0, 0, 0, 0],
                "nhood_kth_distance": [1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            },
            index=[f"c{i}" for i in range(8)],
        ),
        var=pd.DataFrame(index=["g1", "g2", "filtered"]),
        layers={"counts": sparse.csr_matrix(expression)},
    )
    data.obsm["nhoods"] = sparse.csr_matrix(
        np.column_stack([np.ones(8), [1, 1, 0, 0, 1, 1, 1, 1], np.arange(8) < 4])
    )
    # Sparse storage may retain explicitly stored zeros for absent cells.
    memberships = data.obsm["nhoods"].toarray()
    rows, cols = np.indices(memberships.shape)
    data.obsm["nhoods"] = sparse.csr_matrix(
        (memberships.ravel(), (rows.ravel(), cols.ravel())), shape=memberships.shape
    )
    return data


def test_neighborhood_expression_keeps_skipped_and_filtered_rows(cells):
    neighborhoods = count_milo_neighborhoods(cells, sample_col="sample")
    result = fit_milo_neighborhood_expression(
        cells,
        neighborhoods,
        design="~condition",
        column="condition",
        baseline="A",
        group_to_compare="B",
        solver="statsmodels",
        layer="counts",
        min_n_cells_per_sample=2,
        fit_kwargs={"regression_model": sm.OLS},
    )
    assert result["nhood"].tolist() == ["0"] * 3 + ["1"] * 3 + ["2"] * 3
    assert result["test_performed"].tolist() == [True] * 6 + [False] * 3
    assert result.loc[0, "log_fc"] == pytest.approx(16)
    assert result.loc[[2, 5, 6, 7, 8], "p_value"].isna().all()
    assert result.loc[[0, 3], "pval_corrected_across_nhoods"].notna().all()
    assert result["log_fc"].dtype == np.float32

    neighborhoods.var["Nhood_size"] = [8, 6, 4]
    source = milo_expression_plot_data(
        neighborhoods, result.iloc[::-1], gene="g1", padj_threshold=1.0
    )
    assert source.obs_names[0] == "2"
    assert source.obs["graph_color"].notna().sum() == 2
    assert "graph_color" not in neighborhoods.var


def test_one_failed_neighborhood_does_not_discard_other_fits(cells):
    class FailsOnFourSamples(sm.OLS):
        def fit(self, *args, **kwargs):
            if len(self.endog) == 4:
                raise RuntimeError("example backend failure")
            return super().fit(*args, **kwargs)

    neighborhoods = count_milo_neighborhoods(cells, sample_col="sample")
    result = fit_milo_neighborhood_expression(
        cells,
        neighborhoods,
        design="~condition",
        column="condition",
        baseline="A",
        group_to_compare="B",
        solver="statsmodels",
        layer="counts",
        min_n_cells_per_sample=2,
        fit_kwargs={"regression_model": FailsOnFourSamples},
    )
    assert result.groupby("nhood")["test_performed"].any().to_dict() == {
        "0": False,
        "1": True,
        "2": False,
    }


def test_negative_neighborhood_positions_match_the_reference(cells):
    neighborhoods = count_milo_neighborhoods(cells, sample_col="sample")
    result = fit_milo_neighborhood_expression(
        cells,
        neighborhoods,
        design="~condition",
        column="condition",
        baseline="A",
        group_to_compare="B",
        solver="statsmodels",
        layer="counts",
        min_n_cells_per_sample=2,
        subset_nhoods=[-3],
        fit_kwargs={"regression_model": sm.OLS},
    )
    assert result.groupby("nhood")["test_performed"].any().to_dict() == {
        "0": True,
        "1": False,
        "2": False,
    }
