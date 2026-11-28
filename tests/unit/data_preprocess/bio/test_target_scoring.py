"""Target calibration must preserve direction and isolate held-out labels."""

import numpy as np
import pytest

from alphadiana.data_preprocess.bio.target_scoring import (
    fit_train_mapping,
    freeze_mapping,
    score_matrix,
)

pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")


@pytest.mark.parametrize("sparse", [False, True])
def test_train_only_serialized_mapping_matches_estimator(tmp_path, sparse):
    ad = pytest.importorskip("anndata")
    x = np.asarray([[0, 0], [1, 0], [0, 1], [2, 1], [-2, 1], [9, 9]], dtype=float)
    if sparse:
        from scipy.sparse import csr_matrix

        values = csr_matrix(x)
    else:
        values = x
    matrix = ad.AnnData(values, obs={"gene": ["control", "A", "B", "C", "D", "held"]})
    matrix.var_names = ["feature1", "feature2"]
    path = tmp_path / "matrix.h5ad"
    matrix.write_h5ad(path)
    benchmark = pd.DataFrame(
        {
            "pert": ["A", "B", "C", "D", "held"],
            "pheno": ["target"] * 5,
            "split": ["train"] * 4 + ["val"],
            "mean_diff": [1.0, -1.0, 1.0, -3.0, 100.0],
        }
    )

    def fit(frame):
        return fit_train_mapping(
            path,
            frame,
            phenotype="target",
            split_column="split",
            control="control",
            alphas=[0.01, 1.0, 10.0],
        )

    model, train_ids, _ = fit(benchmark)
    assert model.feature_names_in_.tolist() == matrix.var_names.tolist()
    with pytest.raises(ValueError, match="training gene axis"):
        freeze_mapping(
            model,
            feature_ids=list(reversed(matrix.var_names)),
            phenotype="target",
            train_ids=train_ids,
        )
    frozen = freeze_mapping(
        model, feature_ids=matrix.var_names, phenotype="target", train_ids=train_ids
    )
    benchmark.loc[benchmark["split"] == "val", "mean_diff"] = -1e12
    other, ids, _ = fit(benchmark)
    assert frozen == freeze_mapping(
        other, feature_ids=matrix.var_names, phenotype="target", train_ids=ids
    )
    assert "held" not in train_ids
    scores = score_matrix(path, frozen, ("A", "B", "C", "D", "held"), control="control")
    np.testing.assert_allclose(
        list(scores.values()),
        model.predict(pd.DataFrame(x[1:], columns=matrix.var_names)),
        atol=1e-12,
    )
    assert scores["A"] > 0 > scores["D"]
    assert score_matrix(path, frozen, (), control="control") == {}
    frozen["feature_ids"] = list(reversed(frozen["feature_ids"]))
    with pytest.raises(ValueError, match="gene axis"):
        score_matrix(path, frozen, ("A",), control="control")


def test_positional_release_columns_take_the_bound_gene_axis(tmp_path):
    ad = pytest.importorskip("anndata")
    x = np.asarray([[0, 0], [1, 0], [0, 1], [2, 1], [-2, 1]], dtype=float)
    matrix = ad.AnnData(x, obs={"gene": ["control", "A", "B", "C", "D"]})
    matrix.var_names = ["0", "1"]
    path = tmp_path / "released.h5ad"
    matrix.write_h5ad(path)
    benchmark = pd.DataFrame(
        {
            "pert": ["A", "B", "C", "D"],
            "pheno": ["target"] * 4,
            "split": ["train"] * 4,
            "mean_diff": [1.0, -1.0, 1.0, -3.0],
        }
    )
    model, train_ids, _ = fit_train_mapping(
        path,
        benchmark,
        phenotype="target",
        split_column="split",
        control="control",
        alphas=[0.01, 1.0],
    )
    frozen = freeze_mapping(
        model, feature_ids=("GENE1", "GENE2"), phenotype="target", train_ids=train_ids
    )
    assert frozen["feature_ids"] == ["GENE1", "GENE2"]
    for wrong in (("GENE1",), ("GENE1", "GENE2", "GENE3")):
        with pytest.raises(ValueError, match="training gene axis"):
            freeze_mapping(model, feature_ids=wrong, phenotype="target", train_ids=train_ids)


def _fit_released(tmp_path, var_names):
    ad = pytest.importorskip("anndata")
    x = np.asarray(
        [[0, 0, 1], [1, 0, 2], [0, 1, 0], [2, 1, 1], [-2, 1, 3], [1, -1, 0]],
        dtype=float,
    )
    matrix = ad.AnnData(x, obs={"gene": ["control", "A", "B", "C", "D", "E"]})
    matrix.var_names = list(var_names)
    path = tmp_path / f"released-{'-'.join(var_names)}.h5ad"
    matrix.write_h5ad(path)
    benchmark = pd.DataFrame(
        {
            "pert": ["A", "B", "C", "D", "E"],
            "pheno": ["target"] * 5,
            "split": ["train"] * 5,
            "mean_diff": [1.0, -1.0, 1.0, -3.0, 0.5],
        }
    )
    return fit_train_mapping(
        path,
        benchmark,
        phenotype="target",
        split_column="split",
        control="control",
        alphas=[0.01, 1.0, 10.0],
    )


def test_positional_release_columns_freeze_like_gene_name_columns(tmp_path):
    genes = ("GENE1", "GENE2", "GENE3")
    positional, positional_ids, _ = _fit_released(tmp_path, ("0", "1", "2"))
    named, named_ids, _ = _fit_released(tmp_path, genes)
    frozen_positional = freeze_mapping(
        positional, feature_ids=genes, phenotype="target", train_ids=positional_ids
    )
    frozen_named = freeze_mapping(
        named, feature_ids=genes, phenotype="target", train_ids=named_ids
    )
    assert frozen_positional["feature_ids"] == frozen_named["feature_ids"] == list(genes)
    np.testing.assert_array_equal(
        frozen_positional["coefficients"], frozen_named["coefficients"]
    )
    assert frozen_positional["intercept"] == frozen_named["intercept"]
    assert frozen_positional == frozen_named


def test_shuffled_positional_release_columns_are_rejected(tmp_path):
    shuffled, train_ids, _ = _fit_released(tmp_path, ("1", "0", "2"))
    with pytest.raises(ValueError, match="training gene axis"):
        freeze_mapping(
            shuffled,
            feature_ids=("GENE1", "GENE2", "GENE3"),
            phenotype="target",
            train_ids=train_ids,
        )


def test_training_targets_must_be_finite_and_unique(tmp_path):
    ad = pytest.importorskip("anndata")
    path = tmp_path / "matrix.h5ad"
    ad.AnnData(np.eye(4), obs={"gene": ["control", "A", "B", "C"]}).write_h5ad(path)
    frame = pd.DataFrame(
        {
            "pert": ["A", "B", "C"],
            "pheno": ["target"] * 3,
            "split": ["train"] * 3,
            "mean_diff": [1.0, 2.0, np.nan],
        }
    )
    with pytest.raises(ValueError, match="finite"):
        fit_train_mapping(
            path,
            frame,
            phenotype="target",
            split_column="split",
            control="control",
            alphas=[1.0],
        )
    with pytest.raises(ValueError, match="unique"):
        fit_train_mapping(
            path,
            pd.concat([frame, frame]),
            phenotype="target",
            split_column="split",
            control="control",
            alphas=[1.0],
        )
