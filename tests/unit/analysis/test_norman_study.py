import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("scanpy")
pytest.importorskip("fast_array_utils")

from alphadiana.analysis.norman_study import annotate_norman_programmes  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.perturbation_spaces import (  # noqa: E402 - optional dependency guards must run first
    nearest_perturbations,
    transfer_observed_labels,
)


def test_norman_programmes_preserve_observed_labels():
    names = [
        "control",
        "CDKN1A",
        "CDKN1B+CDKN1A",
        "CDKN1A+CDKN1B",
        "other",
        "control+control",
        "CDKN1A+CDKN1A",
        "HOXC13",
    ]
    adata = ad.AnnData(
        obs=pd.DataFrame(
            {"perturbation_name": pd.Categorical(names)}, index=list("abcdefgh")
        )
    )
    annotate_norman_programmes(adata)
    assert adata.obs["gene_programme"].tolist() == [
        "Control",
        "G1 cell cycle",
        "G1 cell cycle",
        "G1 cell cycle",
        "Unknown",
        "Unknown",
        "Unknown",
        "Pioneer factors",
    ]
    assert adata.obs["perturbation_name"].tolist() == names


def test_transfer_uses_incoming_graph_weights_and_reports_entropy():
    adata = ad.AnnData(
        obs=pd.DataFrame(
            {"programme": ["Group B", "Unknown", "Group A", "Unknown"]},
            index=["b", "q", "a", "tied"],
        ),
        obsp={
            "custom": sparse.csr_matrix(
                [[0, 1, 0, 1], [0, 0, 10, 5], [0, 2, 0, 1], [0, 0, 0, 0]]
            )
        },
        uns={"edges": {"connectivities_key": "custom"}},
    )
    transfer_observed_labels(
        adata, target_column="programme", target_val="Unknown", neighbors_key="edges"
    )
    assert adata.obs["programme"].tolist() == [
        "Group B",
        "Group A",
        "Group A",
        "Group A",
    ]
    np.testing.assert_allclose(
        adata.obs["perturbation_transfer_uncertainty"],
        [0, -(np.log(1 / 3) / 3 + 2 * np.log(2 / 3) / 3), 0, np.log(2)],
    )


def test_profile_ranking_honors_explicit_representation():
    pytest.importorskip("sklearn")
    data = ad.AnnData(
        np.array([[0.0], [1.0], [3.0]]),
        obs=pd.DataFrame(index=["left", "mid", "right"]),
        obsp={"distances": sparse.csr_matrix([[0, 9, 2], [9, 0, 1], [2, 1, 0]])},
        obsm={"coords": np.array([[0.0], [1.0], [3.0]])},
    )
    assert nearest_perturbations(data, "left").index.tolist() == ["right", "mid"]
    assert nearest_perturbations(data, "left", embedding_key="coords")[
        "distance"
    ].tolist() == [1.0, 3.0]
    data.uns["neighbors"] = {"distances_key": "distances"}
    data.obsp["distances"][0, 2] = 0
    assert nearest_perturbations(data, "left").index.tolist() == ["mid", "right"]


def test_label_transfer_retains_literal_labels_and_abstains_without_evidence():
    adata = ad.AnnData(
        obs=pd.DataFrame(
            {"programme": ["A|B", "Other", "Unknown", "Unknown"]},
            index=["a", "b", "query", "isolated"],
        ),
        obsp={
            "connectivities": sparse.csr_matrix(
                [[0, 0, 2, 0], [0, 0, 1, 0], [0, 0, 0, 0], [0, 0, 0, 0]]
            )
        },
        uns={"neighbors": {"connectivities_key": "connectivities"}},
    )
    reference = adata.copy()
    transfer_observed_labels(adata, target_column="programme", target_val="Unknown")
    assert adata.obs["programme"].tolist() == ["A|B", "Other", "A|B", "Unknown"]
    assert np.isnan(adata.obs.loc["isolated", "perturbation_transfer_uncertainty"])
    transfer_observed_labels(
        reference,
        target_column="programme",
        target_val="Unknown",
        keep_unresolved=False,
    )
    assert reference.obs["programme"].tolist() == ["A|B", "Other", "A|B", "A|B"]
    np.testing.assert_array_equal(
        reference.obs["perturbation_transfer_uncertainty"],
        adata.obs["perturbation_transfer_uncertainty"],
    )


def test_label_transfer_updates_rows_even_with_duplicate_observation_names():
    with pytest.warns(UserWarning, match="Observation names are not unique"):
        adata = ad.AnnData(
            obs=pd.DataFrame(
                {"programme": ["Keep this", "Unknown", "Chosen"]},
                index=["same", "same", "reference"],
            ),
            obsp={"conn": sparse.csr_matrix([[0, 0, 0], [0, 0, 0], [0, 2, 0]])},
            uns={"neighbors": {"connectivities_key": "conn"}},
        )
    transfer_observed_labels(adata, target_column="programme", target_val="Unknown")
    assert adata.obs["programme"].tolist() == ["Keep this", "Chosen", "Chosen"]
