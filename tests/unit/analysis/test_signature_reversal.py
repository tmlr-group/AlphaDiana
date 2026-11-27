import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")

from alphadiana.analysis.signature_reversal import signature_reversal  # noqa: E402 - optional dependency guards must run first


def test_connectivity_uses_tie_groups_and_saves_query(tmp_path):
    matrix = np.array([[7, 5, 4, 2, 1, 0], [0, 1, 1, 3, 4, 5], [4, 4, 4, 4, 4, 4]])
    names = ["g1", "g2/A", "g3", "g4", "g5", "g6"]
    data = ad.AnnData(matrix, var=pd.DataFrame(index=names))
    query = {"g2/A": 1.0, "g4": -1.0}
    result = signature_reversal(data, query)
    order = [2, 0, 1, 3, 4, 5]
    permuted = data[:, order].copy()
    pd.testing.assert_frame_equal(result, signature_reversal(permuted, query))
    assert result.loc["2", "signature_reversal_connectivity"] == 0.0
    path = tmp_path / "signatures.h5ad"
    data.write_h5ad(path)
    stored = ad.read_h5ad(path)
    assert (
        stored.uns["signature_reversal"]["query_signature"].loc["g2/A", "value"] == 1.0
    )
    pd.testing.assert_frame_equal(result, stored.obs)


def test_unmatched_query_arm_leaves_existing_results_untouched():
    data = ad.AnnData(np.array([[1, 0], [0, 1]], dtype=float))
    with pytest.raises(ValueError, match="query-down"):
        signature_reversal(data, up_genes=["0"], down_genes=["missing"])
    assert "signature_reversal" not in data.uns
    assert data.obs.empty


def test_equal_excursions_pick_positive_score_under_tied_feature_permutation():
    data = ad.AnnData(np.array([[-1, -1, -2, -1, -1, 0]]))
    result = signature_reversal(data, up_genes=["3"])
    reordered = data[:, [3, 1, 0, 4, 2, 5]].copy()
    pd.testing.assert_frame_equal(result, signature_reversal(reordered, up_genes=["3"]))
    assert result.loc["0", "signature_reversal_connectivity"] == pytest.approx(0.2)


def test_sparse_duplicate_coordinates_are_summed_before_validation():
    sparse = pytest.importorskip("scipy.sparse")
    data = ad.AnnData(
        sparse.csr_matrix(([3.0, 4.0, 5.0], [0, 0, 1], [0, 3]), shape=(1, 2))
    )
    result = signature_reversal(data, up_genes=["0"])
    assert result.loc["0", "signature_reversal_connectivity"] == 1.0
    data.X.data[:2] = 1e308
    with pytest.raises(ValueError, match="non-finite"):
        signature_reversal(data, up_genes=["0"], key_added="failed")
    with pytest.raises(ValueError, match="H5AD key"):
        signature_reversal(data, up_genes=["0"], key_added="study/contrast")
    assert set(data.uns) == {"signature_reversal"}
