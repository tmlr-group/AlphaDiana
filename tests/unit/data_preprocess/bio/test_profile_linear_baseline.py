"""Unit tests for Item 1: train-only PCA gene embedding and bilateral linear baseline."""

from __future__ import annotations

import numpy as np
import pytest

from alphadiana.data_preprocess.bio.profile import (
    build_baseline_submission,
    compute_linear_additive_predictions,
    compute_pca_gene_embedding,
    compute_train_mean_predictions,
    fit_linear_additive_baseline,
    generate_single_gene_split,
)
from alphadiana.scorer.bio.profile_models import compute_gene_axis_digest


def _make_synthetic_dataset(seed: int = 7, n_genes: int = 30, n_perts: int = 24):
    rng = np.random.default_rng(seed)
    gene_names = [f"GENE{i:03d}" for i in range(n_genes)]
    # 20 genes inside gene_names, 4 extra genes absent from gene_names
    perts = [f"GENE{i:03d}+ctrl" for i in range(20)] + [f"EXT{i:02d}+ctrl" for i in range(4)]
    manifest = generate_single_gene_split(
        dataset_id="norman_k562",
        conditions=["ctrl", *perts],
        seed=42,
    )
    ctrl_mean = rng.normal(loc=2.0, scale=0.5, size=n_genes)
    # Generate low-rank perturbation effects so linear model has non-trivial signal.
    true_u = rng.normal(size=(n_genes, 4))
    true_w = rng.normal(size=(4, 4))
    profiles: dict[str, np.ndarray] = {}
    for p in perts:
        gene = p.split("+")[0]
        if gene in gene_names:
            idx = gene_names.index(gene)
            profiles[p] = ctrl_mean + true_u @ (true_w @ true_u[idx]) + rng.normal(scale=0.05, size=n_genes)
        else:
            profiles[p] = ctrl_mean + rng.normal(scale=0.1, size=n_genes)
    return manifest, gene_names, ctrl_mean, profiles


def test_pca_embedding_is_train_only_deterministic_and_requires_allowlist() -> None:
    manifest, gene_names, ctrl_mean, all_profiles = _make_synthetic_dataset()
    train_perts = manifest.perturbations_for("train")
    val_perts = manifest.perturbations_for("val")
    test_perts = manifest.perturbations_for("test")

    train_only = {p: all_profiles[p] for p in train_perts}
    reversed_train_only = {p: all_profiles[p] for p in reversed(train_perts)}

    # Omitting allowed_train_perturbations or passing None/empty is strictly rejected (P1 guard).
    with pytest.raises(TypeError):
        compute_pca_gene_embedding(  # type: ignore[call-arg]
            train_only,
            gene_names=gene_names,
            ctrl_mean=ctrl_mean,
            n_components=10,
        )
    with pytest.raises(TypeError, match="allowed_train_perturbations"):
        compute_pca_gene_embedding(
            train_only,
            gene_names=gene_names,
            ctrl_mean=ctrl_mean,
            n_components=10,
            allowed_train_perturbations=None,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="must not be empty"):
        compute_pca_gene_embedding(
            train_only,
            gene_names=gene_names,
            ctrl_mean=ctrl_mean,
            n_components=10,
            allowed_train_perturbations=[],
        )

    emb1 = compute_pca_gene_embedding(
        train_only,
        gene_names=gene_names,
        ctrl_mean=ctrl_mean,
        n_components=10,
        allowed_train_perturbations=train_perts,
    )
    emb2 = compute_pca_gene_embedding(
        reversed_train_only,
        gene_names=gene_names,
        ctrl_mean=ctrl_mean,
        n_components=10,
        allowed_train_perturbations=train_perts,
    )
    assert emb1.embeddings.shape == (len(gene_names), 10)
    assert emb1.digest == emb2.digest
    assert np.array_equal(emb1.embeddings, emb2.embeddings)
    emb1.verify_digest()

    # Passing a ProfileSplitManifest directly binds split_manifest_digest and rejects held-out IDs.
    emb_manifest = compute_pca_gene_embedding(
        train_only,
        gene_names=gene_names,
        ctrl_mean=ctrl_mean,
        n_components=10,
        allowed_train_perturbations=manifest,
    )
    assert emb_manifest.split_manifest_digest == manifest.digest
    emb_manifest.verify_digest()

    # Leakage guard: any val or test perturbation ID must fail immediately.
    leaked_val = {**train_only, val_perts[0]: all_profiles[val_perts[0]]}
    with pytest.raises(ValueError, match="non-train perturbation IDs"):
        compute_pca_gene_embedding(
            leaked_val,
            gene_names=gene_names,
            ctrl_mean=ctrl_mean,
            n_components=10,
            allowed_train_perturbations=manifest,
        )

    leaked_test = {**train_only, test_perts[0]: all_profiles[test_perts[0]]}
    with pytest.raises(ValueError, match="non-train perturbation IDs"):
        compute_pca_gene_embedding(
            leaked_test,
            gene_names=gene_names,
            ctrl_mean=ctrl_mean,
            n_components=10,
            allowed_train_perturbations=train_perts,
        )

    # Control or double perturbation keys are also rejected from train_pseudobulk.
    with pytest.raises(ValueError, match="single-gene perturbations only"):
        compute_pca_gene_embedding(
            {**train_only, "ctrl": ctrl_mean},
            gene_names=gene_names,
            ctrl_mean=ctrl_mean,
            n_components=10,
            allowed_train_perturbations=train_perts,
        )


def test_bilateral_formula_matches_closed_form_and_exact_train_mean_fallback() -> None:
    manifest, raw_genes, ctrl_mean, all_profiles = _make_synthetic_dataset()
    train_perts = manifest.perturbations_for("train")
    test_perts = manifest.perturbations_for("test")

    # Eval axis is a strict subset of raw_genes (like 2,000 STATE X_hvg inside 8.5k raw genes).
    eval_genes = raw_genes[:15]
    eval_idx = np.arange(15)

    train_raw = {p: all_profiles[p] for p in train_perts}
    # Deliberately reverse insertion order to verify bit-for-bit order invariance vs train_mean.
    train_eval = {p: all_profiles[p][eval_idx] for p in reversed(train_perts)}

    emb = compute_pca_gene_embedding(
        train_raw,
        gene_names=raw_genes,
        ctrl_mean=ctrl_mean,
        n_components=10,
        allowed_train_perturbations=manifest,
    )

    target_perts = [*test_perts, "UNSEEN_MISSING_GENE+ctrl"]
    lam = 0.1
    fit = fit_linear_additive_baseline(
        train_eval,
        target_perts,
        gene_embedding=emb,
        eval_gene_names=eval_genes,
        ridge_lambda=lam,
        allowed_train_perturbations=manifest,
    )

    # Check shape, finiteness, and submission validation on the eval gene axis.
    eval_digest = compute_gene_axis_digest(eval_genes)
    sub = build_baseline_submission(
        fit.predictions,
        target_perts,
        gene_axis_digest=eval_digest,
        expected_n_genes=len(eval_genes),
    )
    assert sub.n_genes == len(eval_genes)

    # Missing gene falls back bit-for-bit identically to compute_train_mean_predictions (P3 fix).
    tm = compute_train_mean_predictions(train_eval, target_perts)
    assert "UNSEEN_MISSING_GENE+ctrl" in fit.target_fallback_perturbations
    assert np.array_equal(fit.intercept, tm["UNSEEN_MISSING_GENE+ctrl"])
    assert np.array_equal(
        fit.predictions["UNSEEN_MISSING_GENE+ctrl"],
        tm["UNSEEN_MISSING_GENE+ctrl"],
    )

    # Verify exact closed-form bilateral ridge equation:
    # W = (G^T G + lam I)^(-1) G^T (Y_train - b) P (P^T P + lam I)^(-1)
    sorted_train = sorted(train_perts)
    y_all = np.column_stack([train_eval[p] for p in sorted_train])
    b = np.mean(np.vstack([train_eval[p] for p in sorted_train]), axis=0)
    g_mat = emb.subset(eval_genes)
    emb_cols = []
    p_rows = []
    for i, p in enumerate(sorted_train):
        gene = p.split("+")[0]
        v = emb.lookup(gene)
        if v is not None:
            emb_cols.append(i)
            p_rows.append(v)
    p_mat = np.vstack(p_rows)
    y_c = y_all[:, emb_cols] - b[:, None]
    eye = np.eye(10)
    expected_w = np.linalg.inv(g_mat.T @ g_mat + lam * eye) @ g_mat.T @ y_c @ p_mat @ np.linalg.inv(
        p_mat.T @ p_mat + lam * eye
    )
    assert np.allclose(fit.weights, expected_w, atol=1e-10)

    # Very large ridge penalty shrinks W -> 0 and predictions -> train_mean.
    huge_lam_preds = compute_linear_additive_predictions(
        train_eval,
        target_perts,
        gene_embedding=emb,
        eval_gene_names=eval_genes,
        ridge_lambda=1e12,
        allowed_train_perturbations=manifest,
    )
    for p in target_perts:
        assert np.allclose(huge_lam_preds[p], tm[p], atol=1e-6)


def test_zero_ridge_lambda_handles_rank_deficient_and_constant_profiles() -> None:
    manifest, raw_genes, _, _ = _make_synthetic_dataset()
    train_perts = manifest.perturbations_for("train")
    test_perts = manifest.perturbations_for("test")

    # Constant profiles yield zero-rank centered PCA matrix and singular Gram matrices.
    const_vec = np.full(len(raw_genes), 1.5, dtype=np.float64)
    const_train = {p: const_vec.copy() for p in train_perts}
    emb_const = compute_pca_gene_embedding(
        const_train,
        gene_names=raw_genes,
        ctrl_mean=const_vec,
        n_components=10,
        allowed_train_perturbations=manifest,
    )
    fit_zero = fit_linear_additive_baseline(
        const_train,
        test_perts,
        gene_embedding=emb_const,
        eval_gene_names=raw_genes,
        ridge_lambda=0.0,
        allowed_train_perturbations=manifest,
    )
    assert np.all(np.isfinite(fit_zero.weights))
    assert np.allclose(fit_zero.weights, 0.0)
    for p in test_perts:
        assert np.array_equal(fit_zero.predictions[p], const_vec)


def test_linear_fit_rejects_omitted_allowlist_and_leaked_train_profiles() -> None:
    manifest, raw_genes, ctrl_mean, all_profiles = _make_synthetic_dataset()
    train_perts = manifest.perturbations_for("train")
    val_perts = manifest.perturbations_for("val")
    train_only = {p: all_profiles[p] for p in train_perts}

    emb = compute_pca_gene_embedding(
        train_only,
        gene_names=raw_genes,
        ctrl_mean=ctrl_mean,
        n_components=10,
        allowed_train_perturbations=manifest,
    )

    with pytest.raises(TypeError):
        fit_linear_additive_baseline(  # type: ignore[call-arg]
            train_only,
            val_perts,
            gene_embedding=emb,
            eval_gene_names=raw_genes,
        )

    with pytest.raises(ValueError, match="non-train perturbation IDs"):
        compute_linear_additive_predictions(
            {**train_only, val_perts[0]: all_profiles[val_perts[0]]},
            val_perts,
            gene_embedding=emb,
            eval_gene_names=raw_genes,
            allowed_train_perturbations=manifest,
        )


def test_gene_embedding_rejects_tampered_centered_mean_and_gene_index_map() -> None:
    import dataclasses

    manifest, raw_genes, ctrl_mean, all_profiles = _make_synthetic_dataset()
    train_perts = manifest.perturbations_for("train")
    train_only = {p: all_profiles[p] for p in train_perts}

    emb = compute_pca_gene_embedding(
        train_only,
        gene_names=raw_genes,
        ctrl_mean=ctrl_mean,
        n_components=10,
        allowed_train_perturbations=manifest,
    )

    # _gene_to_index must be immutable (MappingProxyType).
    with pytest.raises(TypeError):
        emb._gene_to_index[raw_genes[0]] = 1  # type: ignore[index]

    # Constructor / dataclasses.replace rejects inconsistent centered_mean or _gene_to_index.
    with pytest.raises(ValueError, match="centered_mean"):
        dataclasses.replace(emb, centered_mean=np.zeros_like(emb.centered_mean))

    swapped_map = dict(emb._gene_to_index)
    swapped_map[raw_genes[0]], swapped_map[raw_genes[1]] = (
        swapped_map[raw_genes[1]],
        swapped_map[raw_genes[0]],
    )
    with pytest.raises(ValueError, match="_gene_to_index"):
        dataclasses.replace(emb, _gene_to_index=swapped_map)

    # Even if fields are bypassed via object.__setattr__, verify_digest() rejects both.
    tampered_mean = dataclasses.replace(emb)
    object.__setattr__(tampered_mean, "centered_mean", np.zeros_like(emb.centered_mean))
    with pytest.raises(ValueError, match="centered_mean integrity check failed"):
        tampered_mean.verify_digest()

    tampered_map = dataclasses.replace(emb)
    object.__setattr__(tampered_map, "_gene_to_index", swapped_map)
    with pytest.raises(ValueError, match="_gene_to_index integrity check failed"):
        tampered_map.verify_digest()

