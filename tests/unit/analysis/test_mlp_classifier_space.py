import numpy as np
import pytest

ad = pytest.importorskip("anndata")
pd = pytest.importorskip("pandas")
sparse = pytest.importorskip("scipy.sparse")
pytest.importorskip("jax")
pytest.importorskip("flax")
pytest.importorskip("optax")

from alphadiana.analysis.mlp_classifier_space import mlp_classifier_space  # noqa: E402 - optional dependency guards must run first


def test_mlp_profiles_align_labels_and_reproduce_a_sparse_fit():
    labels = np.repeat(["b", "a"], 18)
    rng = np.random.default_rng(79)
    counts = rng.poisson(4, size=(len(labels), 8)).astype(np.float32)
    obs = pd.DataFrame(
        {"perturbation": labels, "plate": np.where(labels == "b", "1", "2")},
        index=[f"cell-{i}" for i in range(len(labels))],
    )
    cells = ad.AnnData(sparse.csr_matrix(counts), obs=obs)
    options = {"batch_size": 8, "hidden_dim": [4, 3], "max_epochs": 2, "seed": 19}

    first = mlp_classifier_space(cells, **options)
    second = mlp_classifier_space(cells, **options)

    assert first.obs_names.tolist() == ["a", "b"]
    assert first.obs["plate"].tolist() == ["2", "1"]
    assert first.shape == (2, 3)
    np.testing.assert_array_equal(first.X, second.X)
    assert first.X.flags.writeable
    assert not cells.obsm
    with pytest.raises(ValueError, match="fewer cells than a full batch"):
        mlp_classifier_space(cells, batch_size=128)
