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
        genes_per_cell = np.asarray((mat > 0).sum(axis=1)).ravel()
    else:
        counts_per_cell = mat.sum(axis=1)
        genes_per_cell = np.count_nonzero(mat > 0, axis=1)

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
    train_cell_labels_hash = hashlib.sha256(
        json.dumps(train_cell_labels, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    train_perturbation_cell_counts = {
        pert: len(pert_to_rows[pert]) for pert in selected_train_perts
    }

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
            "train_perturbation_cell_counts": train_perturbation_cell_counts,
            "train_cell_labels_sha256": f"sha256:{train_cell_labels_hash}",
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


def _decode_hdf5_str_array(raw: np.ndarray) -> np.ndarray:
    arr = np.asarray(raw)
    if arr.dtype.kind == "S":
        return np.asarray([val.decode("utf-8") for val in arr.tolist()], dtype=object)
    if arr.dtype == object:
        return np.asarray(
            [val.decode("utf-8") if isinstance(val, (bytes, bytearray)) else str(val) for val in arr.tolist()],
            dtype=object,
        )
    return np.asarray([str(val) for val in arr.tolist()], dtype=object)


def _decode_categorical_codes(categories: np.ndarray, codes: np.ndarray) -> np.ndarray:
    cats = _decode_hdf5_str_array(categories)
    code_arr = np.asarray(codes, dtype=np.int64)
    if np.all(code_arr >= 0):
        return cats[code_arr]
    out = np.empty(code_arr.shape[0], dtype=object)
    valid = code_arr >= 0
    out[valid] = cats[code_arr[valid]]
    out[~valid] = "nan"
    return out


def _read_hdf5_str_node(h5file: Any, elem: Any) -> np.ndarray:
    """Decode an HDF5 string, categorical, or nullable-array node into a 1-D str object array."""
    import h5py

    if isinstance(elem, h5py.Group):
        enc = elem.attrs.get("encoding-type", "")
        if isinstance(enc, bytes):
            enc = enc.decode("utf-8")
        if enc == "categorical" or ("categories" in elem and "codes" in elem):
            cats = _read_hdf5_str_node(h5file, elem["categories"])
            return _decode_categorical_codes(cats, elem["codes"][:])
        if enc in ("nullable-string-array", "nullable-integer", "nullable-boolean") or (
            "values" in elem and "mask" in elem
        ):
            vals = _decode_hdf5_str_array(elem["values"][:])
            mask = np.asarray(elem["mask"][:], dtype=bool)
            if mask.shape != vals.shape:
                raise ValueError(
                    f"nullable array mask shape {mask.shape} != values shape {vals.shape}"
                )
            out = vals.copy()
            out[mask] = "nan"
            return out
        raise ValueError(f"unsupported HDF5 group encoding {enc!r}")

    # Legacy AnnData categorical via HDF5 object reference attribute.
    if "categories" in elem.attrs:
        cat_ref = elem.attrs["categories"]
        cats = _read_hdf5_str_node(h5file, h5file[cat_ref])
        return _decode_categorical_codes(cats, elem[:])

    return _decode_hdf5_str_array(elem[:])


def _read_hdf5_table_column(h5file: Any, group_name: str, col_name: str) -> np.ndarray:
    """Read a single ``obs`` or ``var`` column directly from HDF5 without opening other groups."""
    import h5py

    grp = h5file[group_name]
    if isinstance(grp, h5py.Dataset):
        if grp.dtype.names is None or col_name not in grp.dtype.names:
            raise KeyError(f"column {col_name!r} not found in HDF5 {group_name!r}")
        return _decode_hdf5_str_array(grp[col_name][:])

    if col_name not in grp:
        raise KeyError(f"column {col_name!r} not found in HDF5 {group_name!r}")

    elem = grp[col_name]
    # Legacy AnnData categorical via __categories subgroup.
    if (
        isinstance(elem, h5py.Dataset)
        and "categories" not in elem.attrs
        and "__categories" in grp
        and col_name in grp["__categories"]
    ):
        cats = _read_hdf5_str_node(h5file, grp["__categories"][col_name])
        return _decode_categorical_codes(cats, elem[:])

    return _read_hdf5_str_node(h5file, elem)


def _contiguous_row_runs(sorted_rows: np.ndarray) -> list[tuple[int, int]]:
    if sorted_rows.size == 0:
        return []
    breaks = np.flatnonzero(np.diff(sorted_rows) != 1) + 1
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [sorted_rows.size]))
    return [
        (int(sorted_rows[s]), int(sorted_rows[e - 1]) + 1)
        for s, e in zip(starts, ends, strict=True)
    ]


def _read_hdf5_selected_x_rows(h5file: Any, keep_rows: np.ndarray) -> Any:
    """Read strictly ``keep_rows`` from ``/X`` without accessing ``/layers`` or held-out rows."""
    import h5py
    from scipy import sparse

    x_node = h5file["X"]
    runs = _contiguous_row_runs(keep_rows)

    if isinstance(x_node, h5py.Dataset):
        if x_node.ndim != 2:
            raise ValueError(f"expected 2-D /X dataset; got shape {x_node.shape}")
        n_cols = int(x_node.shape[1])
        out = np.empty((keep_rows.size, n_cols), dtype=x_node.dtype)
        # Batch strictly increasing row indices into HDF5 hyperslab selections so
        # scattered train rows stay fast while never selecting held-out rows.
        chunk_rows = 8192
        for start in range(0, keep_rows.size, chunk_rows):
            stop = min(start + chunk_rows, keep_rows.size)
            batch_rows = keep_rows[start:stop]
            if batch_rows.size > 0 and int(batch_rows[-1]) - int(batch_rows[0]) + 1 == batch_rows.size:
                out[start:stop] = x_node[int(batch_rows[0]) : int(batch_rows[-1]) + 1, :]
            else:
                out[start:stop] = x_node[batch_rows, :]
        return out

    if not isinstance(x_node, h5py.Group):
        raise TypeError(f"unsupported /X HDF5 node type: {type(x_node).__name__}")

    enc = x_node.attrs.get("encoding-type", "")
    if isinstance(enc, bytes):
        enc = enc.decode("utf-8")
    shape = tuple(int(v) for v in x_node.attrs["shape"])
    n_obs, n_vars = shape

    if enc == "csr_matrix":
        indptr = np.asarray(x_node["indptr"][:], dtype=np.int64)
        data_ds = x_node["data"]
        indices_ds = x_node["indices"]
        data_chunks: list[np.ndarray] = []
        index_chunks: list[np.ndarray] = []
        row_lengths: list[np.ndarray] = []
        for r0, r1 in runs:
            row_lengths.append(np.diff(indptr[r0 : r1 + 1]))
            p0 = int(indptr[r0])
            p1 = int(indptr[r1])
            if p1 > p0:
                data_chunks.append(np.asarray(data_ds[p0:p1]))
                index_chunks.append(np.asarray(indices_ds[p0:p1]))
        all_lengths = (
            np.concatenate(row_lengths) if row_lengths else np.empty(0, dtype=np.int64)
        )
        new_indptr = np.empty(keep_rows.size + 1, dtype=np.int64)
        new_indptr[0] = 0
        np.cumsum(all_lengths, out=new_indptr[1:])
        data_all = (
            np.concatenate(data_chunks)
            if data_chunks
            else np.empty(0, dtype=data_ds.dtype)
        )
        indices_all = (
            np.concatenate(index_chunks)
            if index_chunks
            else np.empty(0, dtype=indices_ds.dtype)
        )
        return sparse.csr_matrix(
            (data_all, indices_all, new_indptr),
            shape=(keep_rows.size, n_vars),
        )

    if enc == "csc_matrix":
        indptr = np.asarray(x_node["indptr"][:], dtype=np.int64)
        data_ds = x_node["data"]
        indices_ds = x_node["indices"]
        row_map = np.full(n_obs, -1, dtype=np.int64)
        row_map[keep_rows] = np.arange(keep_rows.size, dtype=np.int64)
        col_data: list[np.ndarray] = []
        col_indices: list[np.ndarray] = []
        col_counts = np.zeros(n_vars, dtype=np.int64)
        for col in range(n_vars):
            p0 = int(indptr[col])
            p1 = int(indptr[col + 1])
            if p1 == p0:
                continue
            rows_c = np.asarray(indices_ds[p0:p1], dtype=np.int64)
            mapped = row_map[rows_c]
            local_keep = np.flatnonzero(mapped >= 0)
            if local_keep.size == 0:
                continue
            # Select ONLY offsets belonging to keep_rows before reading /X/data so
            # zero held-out expression values enter memory.
            data_offsets = p0 + local_keep
            value_chunks = [
                np.asarray(data_ds[o0:o1]) for o0, o1 in _contiguous_row_runs(data_offsets)
            ]
            col_indices.append(mapped[local_keep])
            col_data.append(
                value_chunks[0] if len(value_chunks) == 1 else np.concatenate(value_chunks)
            )
            col_counts[col] = int(local_keep.size)
        new_indptr = np.empty(n_vars + 1, dtype=np.int64)
        new_indptr[0] = 0
        np.cumsum(col_counts, out=new_indptr[1:])
        data_all = (
            np.concatenate(col_data) if col_data else np.empty(0, dtype=data_ds.dtype)
        )
        indices_all = (
            np.concatenate(col_indices)
            if col_indices
            else np.empty(0, dtype=indices_ds.dtype)
        )
        return sparse.csc_matrix(
            (data_all, indices_all, new_indptr),
            shape=(keep_rows.size, n_vars),
        ).tocsr()

    raise ValueError(f"unsupported /X HDF5 encoding-type: {enc!r}")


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

    Reads ONLY the perturbation label column, ``var/gene_name``, and selected train
    plus control rows of ``/X`` directly through HDF5 so ancillary matrices such as
    ``/layers`` and held-out val/test/combinatorial rows are never read into memory.
    """
    import h5py  # lazy optional scientific dependency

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

    with h5py.File(Path(h5ad_path), "r") as h5file:
        obs_pert_all = _read_hdf5_table_column(h5file, "obs", obs_col)
        gene_names = _read_hdf5_table_column(h5file, "var", "gene_name").tolist()

        keep_rows = np.flatnonzero(
            np.asarray(
                [(p == control_token or p in active_train) for p in obs_pert_all.tolist()],
                dtype=bool,
            )
        )
        if keep_rows.size == 0:
            raise ValueError(f"no train or control cells found in {h5ad_path}")

        x_mem = _read_hdf5_selected_x_rows(h5file, keep_rows)
        obs_mem = obs_pert_all[keep_rows]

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
