"""Train-only H5AD and in-memory loader with strict split anti-leakage guards.

Loads ONLY cells belonging to ``manifest.perturbations_for("train")`` plus the
exact control cell set used by the protected bundle builder, refuses any
val/test/combinatorial perturbation ID, and computes a deterministic content
digest over the exact cells and values returned.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np

from alphadiana.data_preprocess.bio.profile.contracts import (
    ProfileSplitManifest,
    canonical_digest,
)
from alphadiana.scorer.bio.profile_models import compute_gene_axis_digest

from .protocol import TrainOnlyProfileData

_STATE_PUBLIC_MAPPING_FILENAME = (
    "sha256-67c30bbfcfbacd36dfefee8d0f605112031c50fcd895f64c58be5f26b5b34960.json"
)


def default_state_gene_axis() -> tuple[str, ...]:
    """Load the frozen 2,000-gene STATE X_hvg axis shared by the 4 Replogle/Nadig datasets."""
    mapping_path = (
        Path(__file__).resolve().parent.parent
        / "public_mappings"
        / _STATE_PUBLIC_MAPPING_FILENAME
    )
    payload = json.loads(mapping_path.read_text(encoding="utf-8"))
    return tuple(str(g) for g in payload["gene_axis"])


def _hash_float_array(arr: np.ndarray) -> str:
    contig = np.ascontiguousarray(arr, dtype="<f8")
    return f"sha256:{hashlib.sha256(contig.tobytes()).hexdigest()}"


def _hash_sparse_or_dense_matrix(mat: Any) -> str:
    hasher = hashlib.sha256()
    if hasattr(mat, "tocsr"):
        csr = mat.tocsr()
        csr.sort_indices()
        hasher.update(np.asarray(csr.shape, dtype="<i8").tobytes())
        hasher.update(np.ascontiguousarray(csr.indptr, dtype="<i8").tobytes())
        hasher.update(np.ascontiguousarray(csr.indices, dtype="<i8").tobytes())
        hasher.update(np.ascontiguousarray(csr.data, dtype="<f8").tobytes())
    else:
        arr = np.ascontiguousarray(mat, dtype="<f8")
        hasher.update(np.asarray(arr.shape, dtype="<i8").tobytes())
        hasher.update(arr.tobytes())
    return f"sha256:{hasher.hexdigest()}"


def _to_dense_float64(mat: Any) -> np.ndarray:
    if hasattr(mat, "toarray"):
        return np.asarray(mat.toarray(), dtype=np.float64)
    return np.asarray(mat, dtype=np.float64)


def _apply_canonical_raw_qc_and_normalize(
    x_raw: Any,
    obs_pert: np.ndarray,
    *,
    min_counts: int = 1000,
    min_genes: int = 500,
    min_cells_per_pert: int = 20,
    target_sum: float = 1e4,
) -> tuple[Any, np.ndarray, np.ndarray]:
    """Exact cell-local QC & log1p normalization matching ``process_single_dataset.py``.

    Matches:
      1. ``sc.pp.filter_cells(adata, min_counts=1000)``
      2. ``sc.pp.filter_cells(adata, min_genes=500)``
      3. ``adata = adata[adata.obs[key].isin(counts[counts >= 20].index)]``
      4. ``sc.pp.normalize_total(adata, target_sum=1e4)``
      5. ``sc.pp.log1p(adata)``

    Every step is strictly cell-local or within-perturbation, so applying it
    after restricting to ``train | {ctrl_token}`` produces identical results
    while never reading or processing val/test cells.
    """
    is_sparse = hasattr(x_raw, "tocsr")
    mat = x_raw.tocsr() if is_sparse else np.asarray(x_raw)
    n_obs = mat.shape[0]
    kept_positions = np.arange(n_obs, dtype=np.int64)

    if is_sparse:
        counts_per_cell = np.asarray(mat.sum(axis=1)).ravel()
        genes_per_cell = np.diff(mat.indptr)
    else:
        counts_per_cell = mat.sum(axis=1)
        genes_per_cell = np.count_nonzero(mat, axis=1)

    qc_mask = (counts_per_cell >= min_counts) & (genes_per_cell >= min_genes)
    mat = mat[qc_mask]
    obs_pert = obs_pert[qc_mask]
    kept_positions = kept_positions[qc_mask]

    # Filter perturbations with >= min_cells_per_pert cells.
    unique_labels, label_counts = np.unique(obs_pert, return_counts=True)
    valid_labels = set(unique_labels[label_counts >= min_cells_per_pert].tolist())
    pert_mask = np.asarray([p in valid_labels for p in obs_pert.tolist()], dtype=bool)
    mat = mat[pert_mask]
    obs_pert = obs_pert[pert_mask]
    kept_positions = kept_positions[pert_mask]

    # Row-wise normalize_total(target_sum=1e4) + log1p (matching scanpy float32/float64 behavior).
    if is_sparse:
        mat = mat.astype(np.float64, copy=True)
        row_sums = np.asarray(mat.sum(axis=1)).ravel()
        scale = np.where(row_sums > 0.0, target_sum / row_sums, 0.0)
        row_lengths = np.diff(mat.indptr)
        mat.data *= np.repeat(scale, row_lengths)
        np.log1p(mat.data, out=mat.data)
    else:
        mat = mat.astype(np.float64, copy=True)
        row_sums = mat.sum(axis=1, keepdims=True)
        scale = np.where(row_sums > 0.0, target_sum / row_sums, 0.0)
        mat *= scale
        np.log1p(mat, out=mat)

    return mat, obs_pert, kept_positions


def _deduplicate_first_occurrence(gene_names: Sequence[str]) -> tuple[tuple[str, ...], list[int]]:
    seen: set[str] = set()
    unique_names: list[str] = []
    col_indices: list[int] = []
    for idx, name in enumerate(gene_names):
        if name not in seen:
            seen.add(name)
            unique_names.append(name)
            col_indices.append(idx)
    return tuple(unique_names), col_indices


def select_train_only_cells(
    *,
    x_matrix: Any,
    obs_perturbations: Sequence[str],
    gene_names: Sequence[str],
    manifest: ProfileSplitManifest,
    control_token: str,
    eval_gene_names: Sequence[str] | None = None,
    requested_train_perturbations: Sequence[str] | None = None,
    apply_raw_qc: bool = False,
    include_raw_embedding_pseudobulk: bool = False,
    store_cell_matrices: bool = True,
    source_row_indices: np.ndarray | None = None,
) -> TrainOnlyProfileData:
    """Select strictly train-split and control cells from a matrix with anti-leakage checks.

    Raises ``ValueError`` if ``requested_train_perturbations`` contains any
    perturbation ID outside ``manifest.perturbations_for("train")`` (including
    any val, test, or combinatorial perturbation ID).
    """
    if not isinstance(manifest, ProfileSplitManifest):
        raise TypeError("manifest must be a ProfileSplitManifest")
    if not isinstance(control_token, str) or not control_token.strip():
        raise ValueError("control_token must be a non-empty string")

    train_allowed = manifest.perturbations_for("train")
    train_allowed_set = set(train_allowed)
    forbidden_heldout = (
        set(manifest.perturbations_for("val"))
        | set(manifest.perturbations_for("test"))
        | set(manifest.combinatorial_perturbations)
    )

    if requested_train_perturbations is not None:
        if isinstance(requested_train_perturbations, (str, bytes)) or not requested_train_perturbations:
            raise ValueError("requested_train_perturbations must be a non-empty sequence of strings")
        requested_set = set(requested_train_perturbations)
        leaked = sorted(requested_set & forbidden_heldout)
        if leaked:
            raise ValueError(
                "refused val/test/combinatorial perturbation IDs in train-only loader: "
                f"{leaked[:5]} (total={len(leaked)})"
            )
        unknown = sorted(requested_set - train_allowed_set)
        if unknown:
            raise ValueError(
                "refused non-train perturbation IDs in train-only loader: "
                f"{unknown[:5]} (total={len(unknown)})"
            )
        selected_train_perts = tuple(sorted(requested_set))
    else:
        selected_train_perts = tuple(sorted(train_allowed))

    selected_train_set = set(selected_train_perts)
    obs_arr = np.asarray([str(p) for p in obs_perturbations], dtype=object)
    if obs_arr.ndim != 1 or obs_arr.shape[0] != x_matrix.shape[0]:
        raise ValueError("obs_perturbations length must match x_matrix row count")

    # Filter strictly to allowed train perturbations + control BEFORE any QC or materialization.
    keep_mask = np.asarray(
        [(p == control_token or p in selected_train_set) for p in obs_arr.tolist()],
        dtype=bool,
    )
    local_selected = np.flatnonzero(keep_mask)
    if local_selected.size == 0:
        raise ValueError("no train or control cells matched the manifest")

    if source_row_indices is not None:
        src_arr = np.asarray(source_row_indices, dtype=np.int64)
        if src_arr.ndim != 1 or src_arr.shape[0] != obs_arr.shape[0]:
            raise ValueError("source_row_indices length must match obs_perturbations")
        selected_orig_rows = src_arr[local_selected]
    else:
        selected_orig_rows = local_selected

    x_sub = x_matrix[local_selected]
    obs_sub = obs_arr[local_selected]

    if apply_raw_qc:
        x_sub, obs_sub, qc_rel_rows = _apply_canonical_raw_qc_and_normalize(x_sub, obs_sub)
        selected_orig_rows = selected_orig_rows[qc_rel_rows]

    # Hard anti-leakage assertion: zero val/test/combinatorial labels may survive.
    surviving_labels = set(obs_sub.tolist())
    leaked_labels = surviving_labels & forbidden_heldout
    if leaked_labels:
        raise AssertionError(f"train-only loader leaked held-out labels: {sorted(leaked_labels)[:5]}")
    unexpected_labels = surviving_labels - selected_train_set - {control_token}
    if unexpected_labels:
        raise AssertionError(
            f"train-only loader retained unexpected labels: {sorted(unexpected_labels)[:5]}"
        )

    raw_gene_list = [str(g) for g in gene_names]
    if len(raw_gene_list) != x_sub.shape[1]:
        raise ValueError("gene_names length must match x_matrix column count")

    # Map gene symbols to first-occurrence column indices (matching process_single_dataset.py).
    first_index: dict[str, int] = {}
    for idx, g in enumerate(raw_gene_list):
        first_index.setdefault(g, idx)

    if eval_gene_names is None:
        ordered_eval_genes, eval_col_indices = _deduplicate_first_occurrence(raw_gene_list)
    else:
        ordered_eval_genes = tuple(str(g) for g in eval_gene_names)
        missing_eval = [g for g in ordered_eval_genes if g not in first_index]
        if missing_eval:
            raise ValueError(
                f"{len(missing_eval)} evaluation genes missing from input matrix: {missing_eval[:5]}"
            )
        eval_col_indices = [first_index[g] for g in ordered_eval_genes]

    gene_axis_digest = compute_gene_axis_digest(ordered_eval_genes)

    # Group surviving rows by label.
    pert_to_rows: dict[str, list[int]] = {}
    for local_idx, label in enumerate(obs_sub.tolist()):
        pert_to_rows.setdefault(label, []).append(local_idx)

    if control_token not in pert_to_rows:
        raise ValueError(f"control_token {control_token!r} has 0 surviving cells")
    missing_train = [p for p in selected_train_perts if p not in pert_to_rows]
    if missing_train:
        raise ValueError(
            f"{len(missing_train)} train perturbations have 0 surviving cells: {missing_train[:5]}"
        )

    ctrl_local_rows = np.asarray(pert_to_rows[control_token], dtype=np.int64)
    train_local_rows_list: list[int] = []
    train_cell_labels: list[str] = []
    for pert in selected_train_perts:
        rows = pert_to_rows[pert]
        train_local_rows_list.extend(rows)
        train_cell_labels.extend([pert] * len(rows))
    train_local_rows = np.asarray(train_local_rows_list, dtype=np.int64)

    # Extract evaluation gene axis slice.
    x_eval = x_sub[:, eval_col_indices]
    ctrl_eval_dense = _to_dense_float64(x_eval[ctrl_local_rows])
    ctrl_mean = np.mean(ctrl_eval_dense, axis=0)

    train_profiles: dict[str, np.ndarray] = {}
    for pert in selected_train_perts:
        rows = np.asarray(pert_to_rows[pert], dtype=np.int64)
        train_profiles[pert] = np.mean(_to_dense_float64(x_eval[rows]), axis=0)

    if store_cell_matrices:
        ctrl_cells_out = ctrl_eval_dense
        train_cells_out = _to_dense_float64(x_eval[train_local_rows])
    else:
        ctrl_cells_out = np.empty((0, len(ordered_eval_genes)), dtype=np.float64)
        train_cells_out = np.empty((0, len(ordered_eval_genes)), dtype=np.float64)

    ctrl_orig_indices = selected_orig_rows[ctrl_local_rows]
    train_orig_indices = selected_orig_rows[train_local_rows]
    obs_index_hash = hashlib.sha256(
        np.ascontiguousarray(ctrl_orig_indices, dtype="<i8").tobytes()
        + b"|"
        + np.ascontiguousarray(train_orig_indices, dtype="<i8").tobytes()
    ).hexdigest()

    eval_ctrl_sha = _hash_sparse_or_dense_matrix(x_eval[ctrl_local_rows])
    eval_train_sha = _hash_sparse_or_dense_matrix(x_eval[train_local_rows])
    train_data_digest = canonical_digest(
        {
            "schema_version": 1,
            "dataset_id": manifest.dataset_id,
            "unit_id": manifest.unit_id,
            "split_manifest_digest": manifest.digest,
            "control_token": control_token,
            "gene_axis_digest": gene_axis_digest,
            "train_perturbation_ids": list(selected_train_perts),
            "n_ctrl_cells": int(ctrl_local_rows.size),
            "n_train_cells": int(train_local_rows.size),
            "obs_index_sha256": f"sha256:{obs_index_hash}",
            "ctrl_eval_matrix_sha256": eval_ctrl_sha,
            "train_eval_matrix_sha256": eval_train_sha,
        }
    )

    emb_gene_names: tuple[str, ...] | None = None
    emb_axis_digest: str | None = None
    emb_ctrl_mean: np.ndarray | None = None
    emb_train_profiles: Mapping[str, np.ndarray] | None = None
    emb_data_digest: str | None = None

    if include_raw_embedding_pseudobulk:
        emb_gene_names, emb_col_indices = _deduplicate_first_occurrence(raw_gene_list)
        emb_axis_digest = compute_gene_axis_digest(emb_gene_names)
        x_emb = x_sub[:, emb_col_indices]
        emb_ctrl_mean = np.asarray(x_emb[ctrl_local_rows].mean(axis=0), dtype=np.float64).ravel()
        raw_profiles: dict[str, np.ndarray] = {}
        emb_hasher = hashlib.sha256()
        emb_hasher.update(np.ascontiguousarray(emb_ctrl_mean, dtype="<f8").tobytes())
        for pert in selected_train_perts:
            rows = np.asarray(pert_to_rows[pert], dtype=np.int64)
            prof = np.asarray(x_emb[rows].mean(axis=0), dtype=np.float64).ravel()
            raw_profiles[pert] = prof
            emb_hasher.update(np.ascontiguousarray(prof, dtype="<f8").tobytes())
        emb_train_profiles = MappingProxyType(raw_profiles)
        emb_data_digest = canonical_digest(
            {
                "schema_version": 1,
                "dataset_id": manifest.dataset_id,
                "split_manifest_digest": manifest.digest,
                "embedding_gene_axis_digest": emb_axis_digest,
                "train_perturbation_ids": list(selected_train_perts),
                "n_ctrl_cells": int(ctrl_local_rows.size),
                "n_train_cells": int(train_local_rows.size),
                "pseudobulk_sha256": f"sha256:{emb_hasher.hexdigest()}",
            }
        )

    return TrainOnlyProfileData(
        dataset_id=manifest.dataset_id,
        unit_id=manifest.unit_id,
        split_manifest_digest=manifest.digest,
        control_token=control_token,
        eval_gene_names=ordered_eval_genes,
        gene_axis_digest=gene_axis_digest,
        train_perturbation_ids=selected_train_perts,
        ctrl_cells=ctrl_cells_out,
        ctrl_mean=ctrl_mean,
        train_cells=train_cells_out,
        train_cell_perturbations=tuple(train_cell_labels),
        train_profiles=MappingProxyType(train_profiles),
        train_data_digest=train_data_digest,
        embedding_gene_names=emb_gene_names,
        embedding_gene_axis_digest=emb_axis_digest,
        embedding_ctrl_mean=emb_ctrl_mean,
        embedding_train_profiles=emb_train_profiles,
        embedding_data_digest=emb_data_digest,
    )


def load_train_only_h5ad(
    h5ad_path: Path,
    manifest: ProfileSplitManifest,
    *,
    eval_gene_names: Sequence[str] | None = None,
    requested_train_perturbations: Sequence[str] | None = None,
    include_raw_embedding_pseudobulk: bool = False,
    store_cell_matrices: bool = True,
) -> TrainOnlyProfileData:
    """Read an H5AD file and return strictly train-split + control data per ``manifest``.

    Uses backed read to index ONLY train + control cell rows before reading expression
    values into memory, so val/test/combinatorial cells never enter the training matrix.
    """
    import anndata as ad  # lazy optional scientific dependency

    if manifest.dataset_id == "norman_k562":
        obs_col = "condition"
        control_token = "ctrl"
        apply_raw_qc = False
        resolved_eval_genes = eval_gene_names
    else:
        obs_col = "gene"
        control_token = "non-targeting"
        apply_raw_qc = True
        resolved_eval_genes = (
            eval_gene_names if eval_gene_names is not None else default_state_gene_axis()
        )

    backed = ad.read_h5ad(Path(h5ad_path), backed="r")
    try:
        obs_pert_all = backed.obs[obs_col].astype(str).to_numpy()
        gene_names = [str(g) for g in backed.var["gene_name"].tolist()]

        train_allowed_set = set(manifest.perturbations_for("train"))
        forbidden_heldout = (
            set(manifest.perturbations_for("val"))
            | set(manifest.perturbations_for("test"))
            | set(manifest.combinatorial_perturbations)
        )
        if requested_train_perturbations is not None:
            req_set = set(requested_train_perturbations)
            leaked = sorted(req_set & forbidden_heldout)
            if leaked:
                raise ValueError(
                    "refused val/test/combinatorial perturbation IDs in train-only loader: "
                    f"{leaked[:5]} (total={len(leaked)})"
                )
            unknown = sorted(req_set - train_allowed_set)
            if unknown:
                raise ValueError(
                    "refused non-train perturbation IDs in train-only loader: "
                    f"{unknown[:5]} (total={len(unknown)})"
                )
            active_train = req_set
        else:
            active_train = train_allowed_set

        keep_rows = np.flatnonzero(
            np.asarray(
                [(p == control_token or p in active_train) for p in obs_pert_all.tolist()],
                dtype=bool,
            )
        )
        if keep_rows.size == 0:
            raise ValueError(f"no train or control cells found in {h5ad_path}")

        sub = backed[keep_rows].to_memory()
        x_mem = sub.X
        obs_mem = obs_pert_all[keep_rows]
    finally:
        backed.file.close()

    return select_train_only_cells(
        x_matrix=x_mem,
        obs_perturbations=obs_mem.tolist(),
        gene_names=gene_names,
        manifest=manifest,
        control_token=control_token,
        eval_gene_names=resolved_eval_genes,
        requested_train_perturbations=requested_train_perturbations,
        apply_raw_qc=apply_raw_qc,
        include_raw_embedding_pseudobulk=include_raw_embedding_pseudobulk,
        store_cell_matrices=store_cell_matrices,
        source_row_indices=keep_rows,
    )


__all__ = [
    "default_state_gene_axis",
    "load_train_only_h5ad",
    "select_train_only_cells",
]
