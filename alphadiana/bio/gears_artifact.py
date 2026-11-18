"""Load or project GEARS candidate scores for Direct Bio / PerturbHD evaluation."""

from __future__ import annotations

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
            raise ValueError(
                f"direct_bio mode 'gears' requires method.kind 'gears'; got {scores.method.kind!r}"
            )
        return scores

    if payload.get("schema") not in {"gears-bio-lock-v1", "gears-perturb-registry-v1"}:
        raise ValueError("unsupported GEARS direct_bio artifact schema")

    return _project_gears_prediction_bundle(public, payload, binding, base)


def _project_gears_prediction_bundle(
    public: BioPublicTask, payload: dict, binding: BoundFile, base: Path
) -> CandidateScores:
    """Project a GEARS expression prediction NPZ onto (candidate_ids x target_ids)."""
    import numpy as np

    root = (base / binding.path).resolve().parent
    pred_rel = payload.get("predictions_path")
    if not isinstance(pred_rel, str) or not pred_rel.strip():
        raise ValueError("GEARS bundle missing predictions_path")

    pred_path = Path(pred_rel)
    if not pred_path.is_absolute():
        pred_path = (root / pred_path).resolve()
        if not pred_path.is_relative_to(root):
            raise ValueError("GEARS predictions_path escapes its bundle directory")
    else:
        pred_path = pred_path.resolve()

    if not pred_path.is_file() or pred_path.is_symlink():
        raise ValueError("GEARS predictions NPZ must be a regular file")

    with np.load(pred_path, allow_pickle=False) as pred_npz:
        if "predictor_mode" in pred_npz.files:
            mode_val = str(pred_npz["predictor_mode"].item())
            if mode_val != "gears":
                raise ValueError(
                    f"GEARS bundle requires predictor_mode 'gears'; got {mode_val!r}"
                )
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
            raise ValueError(f"target {target!r} is absent from GEARS gene axis")
        t_idx = gene_to_idx[target]
        if cand in pert_to_idx:
            val = float(delta_matrix[pert_to_idx[cand], t_idx])
            if score_mode == "abs_delta":
                val = abs(val)
        elif cand in unsupported:
            val = unsupported_fallback
        else:
            raise ValueError(
                f"supported candidate {cand!r} is absent from GEARS perturbation axis"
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
