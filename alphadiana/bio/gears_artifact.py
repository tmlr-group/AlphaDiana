"""Load or project GEARS candidate scores for Direct Bio / PerturbHD evaluation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from .score_artifact import (
    BioMethod,
    BioPublicTask,
    BoundFile,
    CandidateScore,
    CandidateScores,
    canonical_digest,
)

FAST_FINGERPRINT_SAMPLE_BYTES = 65536
_FINGERPRINT_RE = re.compile(r"^sz[1-9][0-9]*_[0-9a-f]{32}$")


def _fast_fingerprint_file(
    path: Path, sample_bytes: int = FAST_FINGERPRINT_SAMPLE_BYTES
) -> str:
    """Compute a bounded-I/O fingerprint (file size + head/tail 64KB) without full-file hashing."""
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("GEARS predictions NPZ is empty")
    h = hashlib.blake2b(digest_size=16)
    h.update(f"size:{size}:".encode("utf-8"))
    with path.open("rb") as f:
        h.update(f.read(sample_bytes))
        if size > sample_bytes * 2:
            f.seek(size - sample_bytes)
            h.update(f.read(sample_bytes))
    return f"sz{size}_{h.hexdigest()}"


def _locked_npz_path(root: Path, relative: str, payload: dict) -> Path:
    raw_rel = Path(relative)
    if raw_rel.is_absolute():
        raise ValueError("GEARS predictions_path escapes its bundle directory")
    resolved_root = root.resolve()
    pred_path = (resolved_root / raw_rel).resolve()
    if not pred_path.is_relative_to(resolved_root):
        raise ValueError("GEARS predictions_path escapes its bundle directory")
    if not pred_path.is_file() or pred_path.is_symlink():
        raise ValueError("bound input must be a regular file")

    fp_pin = payload.get("predictions_fingerprint")
    if not isinstance(fp_pin, str) or _FINGERPRINT_RE.fullmatch(fp_pin.strip()) is None:
        raise ValueError("invalid GEARS predictions_fingerprint")

    if _fast_fingerprint_file(pred_path) != fp_pin.strip():
        raise ValueError("GEARS predictions_fingerprint mismatch")
    return pred_path


def load_gears_candidate_scores(
    public: BioPublicTask, binding: BoundFile, base: Path
) -> CandidateScores:
    """Load a saved GEARS CandidateScores JSON or project a locked GEARS prediction bundle."""
    raw_bytes = binding.read(base)
    try:
        payload = json.loads(raw_bytes)
    except (ValueError, TypeError):
        raise ValueError("invalid GEARS score artifact JSON") from None

    if not isinstance(payload, dict):
        raise ValueError("GEARS score artifact must be a JSON object")

    if payload.get("protocol") == "bio.candidate_scores.v1":
        try:
            scores = CandidateScores.model_validate_json(raw_bytes)
        except ValueError:
            raise ValueError("invalid saved GEARS candidate-score artifact") from None
        if scores.method.kind != "gears":
            raise ValueError("direct_bio mode 'gears' requires method.kind 'gears'")
        return scores

    if payload.get("schema") not in {"gears-bio-lock-v1", "gears-perturb-registry-v1"}:
        raise ValueError("unsupported GEARS direct_bio artifact schema")

    return _project_gears_prediction_bundle(public, payload, binding, base)


def _project_gears_prediction_bundle(
    public: BioPublicTask, payload: dict, binding: BoundFile, base: Path
) -> CandidateScores:
    """Project a locked GEARS expression prediction NPZ onto (candidate_ids x target_ids)."""
    import numpy as np

    root = (base / binding.path).resolve().parent
    pred_rel = payload.get("predictions_path")
    if not isinstance(pred_rel, str) or not pred_rel.strip():
        raise ValueError("GEARS bundle missing predictions_path")

    pred_path = _locked_npz_path(root, pred_rel, payload)

    with np.load(pred_path, allow_pickle=False) as pred_npz:
        if "predictor_mode" in pred_npz.files:
            mode_val = str(pred_npz["predictor_mode"].item())
            if mode_val != "gears":
                raise ValueError("GEARS bundle requires predictor_mode 'gears'")
        gene_names = [str(g) for g in pred_npz["gene_names"].tolist()]
        pert_names = [str(p) for p in pred_npz["pert_names"].tolist()]
        pred_matrix = np.asarray(pred_npz["pred_matrix"], dtype=np.float64)
        if "ctrl_mean" in pred_npz.files:
            ctrl_mean = np.asarray(pred_npz["ctrl_mean"], dtype=np.float64)
        elif isinstance(payload.get("ctrl_mean"), list):
            ctrl_mean = np.asarray(payload["ctrl_mean"], dtype=np.float64)
        else:
            raise ValueError("GEARS bundle requires ctrl_mean baseline vector")

    if pred_matrix.shape != (len(pert_names), len(gene_names)):
        raise ValueError("GEARS pred_matrix shape mismatch")
    if ctrl_mean.shape != (len(gene_names),):
        raise ValueError("GEARS ctrl_mean shape mismatch")
    if not (np.isfinite(pred_matrix).all() and np.isfinite(ctrl_mean).all()):
        raise ValueError("GEARS predictions or ctrl_mean contain non-finite values")

    gene_to_idx = {g: idx for idx, g in enumerate(gene_names)}
    pert_to_idx = {p: idx for idx, p in enumerate(pert_names)}

    delta_matrix = pred_matrix - ctrl_mean[None, :]
    score_mode = str(payload.get("score_mode", "signed_delta"))
    if score_mode not in {"signed_delta", "abs_delta"}:
        raise ValueError("GEARS score_mode must be 'signed_delta' or 'abs_delta'")

    unsupported = set(public.unsupported_candidate_ids)
    unsupported_fallback = float(payload.get("unsupported_score", 0.0))
    if not math.isfinite(unsupported_fallback):
        raise ValueError("GEARS unsupported_score must be finite")

    rows: list[CandidateScore] = []
    for cand, target in public.evaluation_index:
        if target not in gene_to_idx:
            raise ValueError("task target is absent from GEARS gene axis")
        t_idx = gene_to_idx[target]
        if cand in pert_to_idx:
            val = float(delta_matrix[pert_to_idx[cand], t_idx])
            if score_mode == "abs_delta":
                val = abs(val)
        elif cand in unsupported:
            val = unsupported_fallback
        else:
            raise ValueError(
                "supported candidate is absent from GEARS perturbation axis"
            )
        rows.append(CandidateScore(pert=cand, pheno=target, hit_score=val))

    ckpt_sha = payload.get("checkpoint_sha256")
    if not isinstance(ckpt_sha, str) or not ckpt_sha.startswith("sha256:"):
        ckpt_sha = canonical_digest({"checkpoint": str(ckpt_sha or binding.sha256)})

    feature_digest = canonical_digest(gene_names)
    ctrl_digest = canonical_digest([round(float(x), 8) for x in ctrl_mean.tolist()])
    ctrl_label = str(payload.get("control_label", "ctrl"))

    return CandidateScores(
        task_digest=public.digest,
        candidate_ids=public.candidate_ids,
        target_ids=public.target_ids,
        method=BioMethod(
            kind="gears",
            name=str(payload.get("method_name", "gears")),
            source_revision=str(
                payload.get("source_revision", "gears-bundle:" + binding.sha256)
            ),
            checkpoint_sha256=ckpt_sha,
            feature_axis_digest=feature_digest,
            control_digest=ctrl_digest,
            control_label=ctrl_label,
        ),
        scores=tuple(rows),
    )
