"""Load or project GEARS candidate scores for Direct Bio / PerturbHD evaluation."""

from __future__ import annotations

import hashlib
import io
import json
import math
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


def _fast_fingerprint_bytes(
    payload: bytes, sample_bytes: int = FAST_FINGERPRINT_SAMPLE_BYTES
) -> str:
    size = len(payload)
    if size <= 0:
        raise ValueError("GEARS predictions NPZ is empty")
    h = hashlib.blake2b(digest_size=16)
    h.update(f"size:{size}:".encode("utf-8"))
    h.update(payload[:sample_bytes])
    if size > sample_bytes * 2:
        h.update(payload[size - sample_bytes :])
    return f"sz{size}_{h.hexdigest()}"


def _locked_npz_bytes(root: Path, relative: str, payload: dict) -> bytes:
    raw_rel = Path(relative)
    if raw_rel.is_absolute():
        raise ValueError("GEARS predictions_path escapes its bundle directory")
    resolved_root = root.resolve()
    pred_path = (resolved_root / raw_rel).resolve()
    if not pred_path.is_relative_to(resolved_root):
        raise ValueError("GEARS predictions_path escapes its bundle directory")

    sha256_pin = payload.get("predictions_sha256")
    fp_pin = payload.get("predictions_fingerprint")
    if isinstance(sha256_pin, str) and sha256_pin.strip():
        digest = (
            sha256_pin
            if sha256_pin.startswith("sha256:")
            else "sha256:" + sha256_pin.strip()
        )
        raw_bytes = BoundFile(path=str(pred_path), sha256=digest).read(Path("/"))
        if isinstance(fp_pin, str) and fp_pin.strip():
            if _fast_fingerprint_bytes(raw_bytes) != fp_pin.strip():
                raise ValueError("GEARS predictions_fingerprint mismatch")
        return raw_bytes

    if isinstance(fp_pin, str) and fp_pin.strip():
        if not pred_path.is_file() or pred_path.is_symlink():
            raise ValueError("bound input must be a regular file")
        raw_bytes = pred_path.read_bytes()
        if _fast_fingerprint_bytes(raw_bytes) != fp_pin.strip():
            raise ValueError("GEARS predictions_fingerprint mismatch")
        return raw_bytes

    raise ValueError(
        "GEARS bundle requires predictions_sha256 or predictions_fingerprint"
    )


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

    npz_bytes = _locked_npz_bytes(root, pred_rel, payload)

    with np.load(io.BytesIO(npz_bytes), allow_pickle=False) as pred_npz:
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
