"""Train-only PCA gene embedding and Ahlmann-Eltze et al. (2025) bilateral linear baseline.

Implements the bilateral regularized linear model from Ahlmann-Eltze, Huber, and
Anders (2025), *Nature Methods* (``const-ae/linear_perturbation_prediction-Paper``,
``benchmark/src/run_linear_pretrained_model.R::solve_y_axb``):

    Y_hat = b + G @ W @ P^T

where:
- ``b`` is ``train_mean`` (canonical mean of training-set perturbation profiles on
  the evaluation gene axis), so ``W = 0`` or missing-embedding fallback reduces
  bit-for-bit identically to Diana's ``train_mean`` baseline;
- ``E`` is a deterministic low-rank PCA gene embedding (default ``K = 10``) built
  strictly from train-split perturbation pseudobulks (and optionally control mean)
  on a train-only measured gene axis (either the evaluation gene axis or the raw
  QC/normalized full gene axis);
- ``G = E[eval_gene_names]`` is the output gene embedding on the evaluation axis;
- ``P = E[perturbed_gene]`` is the input perturbation gene embedding;
- ``W = (G^T G + lambda I)^(-1) G^T (Y_train - b) P (P^T P + lambda I)^(-1)``
  for ``lambda > 0``, and the minimum-norm least-squares solution
  ``G^+ (Y_train - b) (P^T)^+`` for ``lambda = 0``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from alphadiana.scorer.bio.profile_models import compute_gene_axis_digest

from .contracts import (
    ProfileSplitManifest,
    canonical_digest,
    classify_perturbation,
    extract_single_gene,
)

DEFAULT_LINEAR_PCA_DIM = 10
DEFAULT_LINEAR_RIDGE_LAMBDA = 0.1


def _as_real_finite_1d(value: np.ndarray | Iterable[float], label: str) -> np.ndarray:
    if isinstance(value, (str, bytes, Mapping)):
        raise TypeError(f"{label} must be a 1-D sequence of real numbers")
    raw = value if isinstance(value, np.ndarray) else np.asarray(list(value))
    if raw.ndim != 1 or raw.size == 0:
        raise ValueError(f"{label} must be a non-empty finite 1-D vector")
    if raw.dtype == np.bool_ or not (
        np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.floating)
    ):
        raise TypeError(f"{label} must contain real numbers")
    arr = raw.astype(np.float64, copy=False)
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{label} must contain finite values")
    return arr


def _validate_optional_digest(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.startswith("sha256:") or len(value) != 71:
        raise ValueError(f"{label} must be a sha256:<64-hex> digest string; got {value!r}")
    return value


def _resolve_allowed_train_perturbations(
    allowed_train_perturbations: Sequence[str] | ProfileSplitManifest,
) -> tuple[set[str], str | None]:
    """Validate and resolve the required train-split perturbation allowlist."""
    if isinstance(allowed_train_perturbations, ProfileSplitManifest):
        return (
            set(allowed_train_perturbations.perturbations_for("train")),
            allowed_train_perturbations.digest,
        )
    if allowed_train_perturbations is None or isinstance(
        allowed_train_perturbations, (str, bytes, Mapping)
    ):
        raise TypeError(
            "allowed_train_perturbations is required and must be a non-empty sequence "
            "of train perturbation IDs or a ProfileSplitManifest"
        )
    allowed_list = list(allowed_train_perturbations)
    if not allowed_list:
        raise ValueError("allowed_train_perturbations must not be empty")
    allowed_set: set[str] = set()
    for pert in allowed_list:
        if not isinstance(pert, str) or not pert:
            raise TypeError("allowed_train_perturbations entries must be non-empty strings")
        if classify_perturbation(pert) != "single":
            raise ValueError(
                "allowed_train_perturbations must contain single-gene perturbations only; "
                f"got {pert!r}"
            )
        allowed_set.add(pert)
    return allowed_set, None


def _validate_train_perturbation_keys(
    keys: Iterable[str],
    *,
    allowed_train_perturbations: Sequence[str] | ProfileSplitManifest,
    label: str,
) -> tuple[tuple[str, ...], set[str], str | None]:
    allowed_set, manifest_digest = _resolve_allowed_train_perturbations(
        allowed_train_perturbations
    )
    ordered = tuple(sorted(keys))
    if not ordered:
        raise ValueError(f"{label} must not be empty")
    for pert in ordered:
        if classify_perturbation(pert) != "single":
            raise ValueError(
                f"{label} must contain single-gene perturbations only; got {pert!r}"
            )
    disallowed = sorted(set(ordered) - allowed_set)
    if disallowed:
        raise ValueError(
            f"{label} contains non-train perturbation IDs (leakage guard): "
            f"{disallowed[:5]} (total disallowed={len(disallowed)})"
        )
    return ordered, allowed_set, manifest_digest


def compute_canonical_train_mean(ordered_vectors: Sequence[np.ndarray]) -> np.ndarray:
    """Canonical reduction shared by ``train_mean`` and the linear baseline intercept."""
    if not ordered_vectors:
        raise ValueError("ordered_vectors must not be empty")
    matrix = np.vstack(ordered_vectors)  # (n_train, n_genes) C-contiguous
    return np.mean(matrix, axis=0)


def _canonicalize_svd_signs(u: np.ndarray) -> np.ndarray:
    """Flip each column of ``u`` so its largest-magnitude entry is positive."""
    out = u.copy()
    for col in range(out.shape[1]):
        idx = int(np.argmax(np.abs(out[:, col])))
        if out[idx, col] < 0.0:
            out[:, col] *= -1.0
    return out


def _compute_gene_embedding_digest(
    *,
    embeddings: np.ndarray,
    n_components: int,
    include_control: bool,
    embedding_gene_axis_digest: str,
    train_perturbation_ids: Sequence[str],
    train_data_digest: str | None = None,
    split_manifest_digest: str | None = None,
    embedding_data_digest: str | None = None,
) -> str:
    raw_bytes = np.ascontiguousarray(embeddings, dtype="<f8").tobytes()
    embeddings_sha256 = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
    payload: dict[str, object] = {
        "schema_version": 1,
        "method": "train_pseudobulk_pca_v1",
        "n_components": int(n_components),
        "include_control": bool(include_control),
        "embedding_gene_axis_digest": embedding_gene_axis_digest,
        "train_perturbation_ids": list(train_perturbation_ids),
        "embeddings_sha256": embeddings_sha256,
    }
    if train_data_digest is not None:
        payload["train_data_digest"] = train_data_digest
    if split_manifest_digest is not None:
        payload["split_manifest_digest"] = split_manifest_digest
    if embedding_data_digest is not None:
        payload["embedding_data_digest"] = embedding_data_digest
    return canonical_digest(payload)


@dataclass(frozen=True)
class GeneEmbeddingResult:
    """Deterministic, train-only PCA gene embedding table ``E``."""

    gene_names: tuple[str, ...]
    embedding_gene_axis_digest: str
    embeddings: np.ndarray
    centered_mean: np.ndarray
    n_components: int
    include_control: bool
    train_perturbation_ids: tuple[str, ...]
    digest: str
    _gene_to_index: Mapping[str, int]
    train_data_digest: str | None = None
    split_manifest_digest: str | None = None
    embedding_data_digest: str | None = None

    def __post_init__(self) -> None:
        expected_index = {gene: idx for idx, gene in enumerate(self.gene_names)}
        if len(expected_index) != len(self.gene_names):
            raise ValueError("gene_embedding.gene_names must not contain duplicate entries")
        if dict(self._gene_to_index) != expected_index:
            raise ValueError(
                "gene_embedding._gene_to_index is inconsistent with gene_names"
            )
        object.__setattr__(self, "_gene_to_index", MappingProxyType(expected_index))

        emb = np.asarray(self.embeddings, dtype=np.float64)
        if emb.ndim != 2 or emb.shape != (len(self.gene_names), self.n_components):
            raise ValueError(
                f"gene_embedding.embeddings shape {emb.shape} != "
                f"({len(self.gene_names)}, {self.n_components})"
            )
        if not np.all(np.isfinite(emb)):
            raise ValueError("gene_embedding.embeddings must contain finite values")
        expected_mean = np.ascontiguousarray(np.mean(emb, axis=0), dtype=np.float64)
        stored_mean = np.asarray(self.centered_mean, dtype=np.float64)
        if stored_mean.shape != expected_mean.shape or not np.array_equal(
            stored_mean, expected_mean
        ):
            raise ValueError(
                "gene_embedding.centered_mean does not match mean(embeddings, axis=0)"
            )

    def __contains__(self, gene: object) -> bool:
        return isinstance(gene, str) and gene in self._gene_to_index

    def compute_expected_digest(self) -> str:
        """Recompute the canonical digest from stored fields and embedding bytes."""
        return _compute_gene_embedding_digest(
            embeddings=self.embeddings,
            n_components=self.n_components,
            include_control=self.include_control,
            embedding_gene_axis_digest=self.embedding_gene_axis_digest,
            train_perturbation_ids=self.train_perturbation_ids,
            train_data_digest=self.train_data_digest,
            split_manifest_digest=self.split_manifest_digest,
            embedding_data_digest=self.embedding_data_digest,
        )

    def verify_digest(self) -> None:
        """Verify ``digest``, axis digest, and derived lookup state against stored matrix."""
        emb = np.asarray(self.embeddings, dtype=np.float64)
        if emb.ndim != 2 or emb.shape != (len(self.gene_names), self.n_components):
            raise ValueError(
                f"gene_embedding.embeddings shape {emb.shape} != "
                f"({len(self.gene_names)}, {self.n_components})"
            )
        if not np.all(np.isfinite(emb)):
            raise ValueError("gene_embedding.embeddings must contain finite values")

        expected_index = {gene: idx for idx, gene in enumerate(self.gene_names)}
        if len(expected_index) != len(self.gene_names):
            raise ValueError("gene_embedding.gene_names must not contain duplicate entries")
        if dict(self._gene_to_index) != expected_index:
            raise ValueError(
                "gene_embedding._gene_to_index integrity check failed: map disagrees with gene_names"
            )

        expected_mean = np.ascontiguousarray(np.mean(emb, axis=0), dtype=np.float64)
        stored_mean = np.asarray(self.centered_mean, dtype=np.float64)
        if stored_mean.shape != expected_mean.shape or not np.array_equal(
            stored_mean, expected_mean
        ):
            raise ValueError(
                "gene_embedding.centered_mean integrity check failed: does not match mean(embeddings, axis=0)"
            )

        expected_axis = compute_gene_axis_digest(self.gene_names)
        if self.embedding_gene_axis_digest != expected_axis:
            raise ValueError(
                "gene_embedding.embedding_gene_axis_digest does not match gene_names: "
                f"{self.embedding_gene_axis_digest} != {expected_axis}"
            )
        expected = self.compute_expected_digest()
        if self.digest != expected:
            raise ValueError(
                f"gene_embedding.digest integrity check failed: {self.digest} != {expected}"
            )

    def lookup(self, gene: str, *, centered: bool = False) -> np.ndarray | None:
        idx = self._gene_to_index.get(gene)
        if idx is None:
            return None
        vec = self.embeddings[idx]
        return (vec - self.centered_mean).copy() if centered else vec.copy()

    def subset(self, target_gene_names: Sequence[str], *, centered: bool = False) -> np.ndarray:
        """Return rows of ``E`` aligned to ``target_gene_names``."""
        if isinstance(target_gene_names, (str, bytes)) or not target_gene_names:
            raise ValueError("target_gene_names must be a non-empty sequence of strings")
        indices: list[int] = []
        missing: list[str] = []
        for gene in target_gene_names:
            idx = self._gene_to_index.get(gene)
            if idx is None:
                missing.append(gene)
            else:
                indices.append(idx)
        if missing:
            raise KeyError(
                f"{len(missing)} evaluation genes are absent from gene_embedding: {missing[:5]}"
            )
        mat = self.embeddings[np.asarray(indices, dtype=np.int64)]
        return (mat - self.centered_mean[None, :]).copy() if centered else mat.copy()

    def centered_matrix(self) -> np.ndarray:
        """Return ``E - mean(E, axis=0)`` (zero vector represents missing-gene fallback)."""
        return (self.embeddings - self.centered_mean[None, :]).copy()


@dataclass(frozen=True)
class LinearAdditiveFitResult:
    """Full fit and prediction record for the bilateral linear/additive baseline."""

    predictions: dict[str, np.ndarray]
    weights: np.ndarray
    intercept: np.ndarray
    ridge_lambda: float
    n_components: int
    gene_embedding_digest: str
    eval_gene_axis_digest: str
    train_total_count: int
    train_embedded_count: int
    train_fallback_count: int
    target_total_count: int
    target_embedded_count: int
    target_fallback_count: int
    target_fallback_perturbations: tuple[str, ...]


def compute_pca_gene_embedding(
    train_pseudobulk: Mapping[str, np.ndarray | Iterable[float]],
    *,
    gene_names: Sequence[str],
    allowed_train_perturbations: Sequence[str] | ProfileSplitManifest,
    ctrl_mean: np.ndarray | Iterable[float] | None = None,
    n_components: int = DEFAULT_LINEAR_PCA_DIM,
    include_control: bool = True,
    train_data_digest: str | None = None,
    split_manifest_digest: str | None = None,
    embedding_data_digest: str | None = None,
) -> GeneEmbeddingResult:
    """Compute a leakage-free PCA gene embedding ``E`` from train-split pseudobulk data.

    Requires ``allowed_train_perturbations`` (a manifest-derived train-split allowlist
    or :class:`ProfileSplitManifest`) so held-out perturbations cannot enter PCA.
    Forms the ``(n_genes, n_conditions)`` matrix from training perturbation mean
    profiles (and ``ctrl_mean`` when ``include_control=True``), column-centers it
    to match R's ``prcomp`` / ``irlba::prcomp_irlba``, computes exact thin SVD,
    canonicalizes singular vector signs, and returns ``E = U[:, :K] * S[:K]``.
    """
    if isinstance(n_components, bool) or not isinstance(n_components, int) or n_components < 1:
        raise ValueError("n_components must be a positive integer")
    if not isinstance(include_control, bool):
        raise TypeError("include_control must be a bool")

    validated_train_digest = _validate_optional_digest(train_data_digest, "train_data_digest")
    validated_split_digest = _validate_optional_digest(
        split_manifest_digest, "split_manifest_digest"
    )
    validated_emb_data_digest = _validate_optional_digest(
        embedding_data_digest, "embedding_data_digest"
    )

    ordered_genes = tuple(gene_names)
    embedding_gene_axis_digest = compute_gene_axis_digest(ordered_genes)
    n_genes = len(ordered_genes)

    train_perts, _, manifest_digest = _validate_train_perturbation_keys(
        train_pseudobulk.keys(),
        allowed_train_perturbations=allowed_train_perturbations,
        label="train_pseudobulk",
    )
    if (
        manifest_digest is not None
        and validated_split_digest is not None
        and manifest_digest != validated_split_digest
    ):
        raise ValueError(
            "split_manifest_digest does not match allowed_train_perturbations.digest"
        )
    resolved_split_digest = (
        manifest_digest if manifest_digest is not None else validated_split_digest
    )

    columns: list[np.ndarray] = []
    for pert in train_perts:
        vec = _as_real_finite_1d(train_pseudobulk[pert], f"train_pseudobulk[{pert!r}]")
        if vec.shape[0] != n_genes:
            raise ValueError(
                f"train_pseudobulk[{pert!r}] length ({vec.shape[0]}) != n_genes ({n_genes})"
            )
        columns.append(vec)

    if include_control:
        if ctrl_mean is None:
            raise ValueError("ctrl_mean is required when include_control=True")
        ctrl_vec = _as_real_finite_1d(ctrl_mean, "ctrl_mean")
        if ctrl_vec.shape[0] != n_genes:
            raise ValueError(f"ctrl_mean length ({ctrl_vec.shape[0]}) != n_genes ({n_genes})")
        columns.append(ctrl_vec)

    # Shape: (n_genes, n_conditions)
    matrix = np.column_stack(columns).astype(np.float64, copy=False)
    max_rank = min(matrix.shape[0], matrix.shape[1])
    if n_components > max_rank:
        raise ValueError(
            f"n_components={n_components} exceeds matrix rank bound min({matrix.shape})={max_rank}"
        )

    # Match R prcomp(X)$x: center columns (conditions), then take U[:, :K] * S[:K].
    centered = matrix - np.mean(matrix, axis=0, keepdims=True)
    u, s, _ = np.linalg.svd(centered, full_matrices=False)
    u_k = _canonicalize_svd_signs(u[:, :n_components])
    embeddings = np.ascontiguousarray(u_k * s[:n_components][None, :], dtype=np.float64)
    centered_mean = np.ascontiguousarray(np.mean(embeddings, axis=0), dtype=np.float64)

    embeddings.setflags(write=False)
    centered_mean.setflags(write=False)

    digest = _compute_gene_embedding_digest(
        embeddings=embeddings,
        n_components=n_components,
        include_control=include_control,
        embedding_gene_axis_digest=embedding_gene_axis_digest,
        train_perturbation_ids=train_perts,
        train_data_digest=validated_train_digest,
        split_manifest_digest=resolved_split_digest,
        embedding_data_digest=validated_emb_data_digest,
    )

    return GeneEmbeddingResult(
        gene_names=ordered_genes,
        embedding_gene_axis_digest=embedding_gene_axis_digest,
        embeddings=embeddings,
        centered_mean=centered_mean,
        n_components=n_components,
        include_control=include_control,
        train_perturbation_ids=train_perts,
        digest=digest,
        _gene_to_index={gene: idx for idx, gene in enumerate(ordered_genes)},
        train_data_digest=validated_train_digest,
        split_manifest_digest=resolved_split_digest,
        embedding_data_digest=validated_emb_data_digest,
    )


def fit_linear_additive_baseline(
    train_eval_profiles: Mapping[str, np.ndarray | Iterable[float]],
    perturbation_ids: Sequence[str],
    *,
    gene_embedding: GeneEmbeddingResult,
    eval_gene_names: Sequence[str],
    allowed_train_perturbations: Sequence[str] | ProfileSplitManifest,
    ridge_lambda: float = DEFAULT_LINEAR_RIDGE_LAMBDA,
) -> LinearAdditiveFitResult:
    """Fit Ahlmann-Eltze et al. (2025) bilateral ridge baseline and predict profiles."""
    if isinstance(ridge_lambda, bool) or not isinstance(ridge_lambda, (int, float)):
        raise TypeError("ridge_lambda must be a real number")
    lam = float(ridge_lambda)
    if not np.isfinite(lam) or lam < 0.0:
        raise ValueError("ridge_lambda must be finite and >= 0")
    if isinstance(perturbation_ids, (str, bytes)) or not perturbation_ids:
        raise ValueError("perturbation_ids must be a non-empty sequence of strings")

    ordered_eval_genes = tuple(eval_gene_names)
    eval_gene_axis_digest = compute_gene_axis_digest(ordered_eval_genes)
    n_eval_genes = len(ordered_eval_genes)

    train_perts, allowed_set, manifest_digest = _validate_train_perturbation_keys(
        train_eval_profiles.keys(),
        allowed_train_perturbations=allowed_train_perturbations,
        label="train_eval_profiles",
    )
    gene_embedding.verify_digest()
    emb_disallowed = sorted(set(gene_embedding.train_perturbation_ids) - allowed_set)
    if emb_disallowed:
        raise ValueError(
            "gene_embedding contains non-train perturbation IDs (leakage guard): "
            f"{emb_disallowed[:5]} (total disallowed={len(emb_disallowed)})"
        )
    if (
        manifest_digest is not None
        and gene_embedding.split_manifest_digest is not None
        and gene_embedding.split_manifest_digest != manifest_digest
    ):
        raise ValueError(
            "gene_embedding.split_manifest_digest does not match allowed_train_perturbations.digest"
        )
    if set(train_perts) != set(gene_embedding.train_perturbation_ids):
        raise ValueError(
            "train_eval_profiles keys must exactly match gene_embedding.train_perturbation_ids "
            "to prevent split mismatch or leakage"
        )

    all_train_rows: list[np.ndarray] = []
    for pert in train_perts:
        vec = _as_real_finite_1d(train_eval_profiles[pert], f"train_eval_profiles[{pert!r}]")
        if vec.shape[0] != n_eval_genes:
            raise ValueError(
                f"train_eval_profiles[{pert!r}] length ({vec.shape[0]}) != n_eval_genes ({n_eval_genes})"
            )
        all_train_rows.append(vec)

    # Intercept b = canonical train_mean over all training perturbations so W=0 and
    # missing-gene fallback match compute_train_mean_predictions bit-for-bit.
    intercept = compute_canonical_train_mean(all_train_rows)
    y_train_all = np.column_stack(all_train_rows)  # (n_eval_genes, n_train)

    g_mat = gene_embedding.subset(ordered_eval_genes)  # (n_eval_genes, K)
    k_dim = gene_embedding.n_components

    embedded_train_indices: list[int] = []
    p_train_rows: list[np.ndarray] = []
    for idx, pert in enumerate(train_perts):
        gene = extract_single_gene(pert)
        emb = gene_embedding.lookup(gene)
        if emb is not None:
            embedded_train_indices.append(idx)
            p_train_rows.append(emb)

    if embedded_train_indices:
        y_centered = y_train_all[:, embedded_train_indices] - intercept[:, None]
        p_mat = np.vstack(p_train_rows)  # (n_train_emb, K)

        if lam > 0.0:
            eye_k = np.eye(k_dim, dtype=np.float64)
            a_lhs = g_mat.T @ g_mat + lam * eye_k
            b_lhs = p_mat.T @ p_mat + lam * eye_k
            rhs = g_mat.T @ y_centered @ p_mat  # (K, K)
            # Solve A_lhs @ W @ B_lhs = rhs  <=>  W = solve(A_lhs, rhs) @ inv(B_lhs)
            left_solved = np.linalg.solve(a_lhs, rhs)
            weights = np.linalg.solve(b_lhs.T, left_solved.T).T
        else:
            # Minimum-norm bilateral least squares: W = G^+ (Y_train - b) (P^T)^+
            # Safely handles rank-deficient or constant training profiles without LinAlgError.
            left_ls = np.linalg.lstsq(g_mat, y_centered, rcond=None)[0]  # (K, n_train_emb)
            weights = np.linalg.lstsq(p_mat, left_ls.T, rcond=None)[0].T  # (K, K)
    else:
        weights = np.zeros((k_dim, k_dim), dtype=np.float64)

    gw = g_mat @ weights  # (n_eval_genes, K)

    predictions: dict[str, np.ndarray] = {}
    target_fallbacks: list[str] = []
    for pert in perturbation_ids:
        gene = extract_single_gene(pert)
        emb = gene_embedding.lookup(gene)
        if emb is None:
            predictions[pert] = intercept.copy()
            target_fallbacks.append(pert)
        else:
            predictions[pert] = (intercept + gw @ emb).astype(np.float64, copy=False)

    return LinearAdditiveFitResult(
        predictions=predictions,
        weights=weights,
        intercept=intercept,
        ridge_lambda=lam,
        n_components=k_dim,
        gene_embedding_digest=gene_embedding.digest,
        eval_gene_axis_digest=eval_gene_axis_digest,
        train_total_count=len(train_perts),
        train_embedded_count=len(embedded_train_indices),
        train_fallback_count=len(train_perts) - len(embedded_train_indices),
        target_total_count=len(perturbation_ids),
        target_embedded_count=len(perturbation_ids) - len(target_fallbacks),
        target_fallback_count=len(target_fallbacks),
        target_fallback_perturbations=tuple(target_fallbacks),
    )


def compute_linear_additive_predictions(
    train_eval_profiles: Mapping[str, np.ndarray | Iterable[float]],
    perturbation_ids: Sequence[str],
    *,
    gene_embedding: GeneEmbeddingResult,
    eval_gene_names: Sequence[str],
    allowed_train_perturbations: Sequence[str] | ProfileSplitManifest,
    ridge_lambda: float = DEFAULT_LINEAR_RIDGE_LAMBDA,
) -> dict[str, np.ndarray]:
    """Compute Ahlmann-Eltze et al. (2025) bilateral linear/additive predictions."""
    return fit_linear_additive_baseline(
        train_eval_profiles,
        perturbation_ids,
        gene_embedding=gene_embedding,
        eval_gene_names=eval_gene_names,
        allowed_train_perturbations=allowed_train_perturbations,
        ridge_lambda=ridge_lambda,
    ).predictions


__all__ = [
    "DEFAULT_LINEAR_PCA_DIM",
    "DEFAULT_LINEAR_RIDGE_LAMBDA",
    "GeneEmbeddingResult",
    "LinearAdditiveFitResult",
    "compute_canonical_train_mean",
    "compute_linear_additive_predictions",
    "compute_pca_gene_embedding",
    "fit_linear_additive_baseline",
]
