import numpy as np
import pytest
from scipy.sparse import csr_matrix

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")

from alphadiana.analysis.perturbation_comparison import (  # noqa: E402 - optional dependency guards must run first
    compare_perturbation_classification,
    compare_perturbation_neighbors,
)
from alphadiana.analysis.perturbation_spaces import (  # noqa: E402 - optional dependency guards must run first
    centroid_space,
    cluster_space,
    distance_space,
    embedding_space,
    evaluate_space_clustering,
)


@pytest.fixture
def cells():
    return ad.AnnData(
        X=np.array(
            [[9.0, 9.0], [0.0, 0.0], [10.0, 10.0], [2.0, 2.0], [12.0, 12.0], [8.0, 8.0]]
        ),
        obs=pd.DataFrame(
            {
                "perturbation": ["B", "A", "B", "A", "B", "excluded"],
                "fixed": ["t", "z", "t", "z", "t", "n"],
                "changing": range(6),
            },
            index=[str(i) for i in range(6)],
        ),
    )


def test_feature_alignment_and_metadata(cells, caplog):
    space = embedding_space(cells, {"A": [1, 2], "unused": [4, 4], "B": [3, 4]})
    assert space.obs_names.tolist() == ["B", "A"]
    assert space.obs["fixed"].tolist() == ["t", "z"]
    assert "changing" not in space.obs
    assert "1 perturbations are missing" in caplog.text
    assert "excluded" in caplog.text
    np.testing.assert_array_equal(space.X, [[3, 4], [1, 2]])
    result = centroid_space(cells, embedding_key=None)
    assert result.obs_names.tolist() == ["A", "B", "excluded"]
    np.testing.assert_array_equal(result.X, [[0, 0], [10, 10], [8, 8]])


def test_distance_axes_follow_requested_groups(cells):
    cells.obsm["X_pca"] = cells.X.copy()
    cells.obs.loc["5", "perturbation"] = None
    result = distance_space(cells, metric="euclidean", groups=["B", "A"])
    assert result.obs_names.tolist() == result.var_names.tolist() == ["B", "A"]
    np.testing.assert_array_equal(result.obsp["distances"], result.X)
    assert result.X[0, 1] == pytest.approx(np.linalg.norm([28 / 3, 28 / 3]))
    result.X[0, 0] = 0.0
    result.obsp["distances"][0, 0] = 0.0


def test_numeric_labels_keep_constant_metadata_and_writable_embedding(cells):
    cells.obs["perturbation"] = [1, 2, 1, 2, 1, 3]
    space = embedding_space(cells, {"1": [0.0, 1.0], "2": [2.0, 3.0]})
    assert space.obs_names.tolist() == ["1", "2"]
    assert space.obs["fixed"].tolist() == ["t", "z"]
    space.X[0, 1] = 5.0
    result = centroid_space(cells, embedding_key=None)
    assert result.obs["fixed"].tolist() == ["t", "z", "n"]


def test_clustering_copy_and_reference_silhouette(cells):
    result, estimator = cluster_space(
        cells,
        method="k-means",
        n_clusters=2,
        random_state=1,
        copy=True,
        return_estimator=True,
    )
    assert "k-means" not in cells.obs
    assert result.obs["k-means"].tolist() == estimator.labels_.tolist()
    measured = evaluate_space_clustering(
        result, true_label_col="perturbation", cluster_col="k-means"
    )
    from sklearn.metrics import silhouette_score

    assert measured["asw"] == silhouette_score(cells.X, cells.obs["perturbation"])


def test_comparison_accepts_mixed_representations_and_checks_neighbor_count():
    real = np.array([[1.0, 2.0], [3.0, 4.0]])
    simulated = real + 0.01
    control = csr_matrix(-real)
    score = compare_perturbation_classification(real, simulated, control)
    assert score == 1.0
    pytest.importorskip("pynndescent")
    with pytest.raises(ValueError, match="number of indexed profiles"):
        compare_perturbation_neighbors(real, simulated, control=control)
    with pytest.raises(ValueError, match="must contain cells"):
        compare_perturbation_neighbors(real, simulated, control=control[:0])
