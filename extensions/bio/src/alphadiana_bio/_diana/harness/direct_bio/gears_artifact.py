"""Load or project GEARS candidate scores for Direct Bio / PerturbHD evaluation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from zipfile import BadZipFile

from alphadiana.benchmarks.bio.score_artifact import (
    BioMethod,
    BioPublicTask,
    BoundFile,
    CandidateScore,
    CandidateScores,
    canonical_digest,
)

_PREDICTIONS_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def _locked_npz_path(root: Path, relative: str) -> Path:
    raw_rel = Path(relative)
    if raw_rel.is_absolute() or ".." in raw_rel.parts:
        raise ValueError("GEARS predictions_path escapes its bundle directory")
    pred_path = root
    for part in raw_rel.parts:
        pred_path /= part
        if pred_path.is_symlink():
            raise ValueError("GEARS predictions_path may not contain symlinks")
    if not pred_path.is_file():
        raise ValueError("bound input must be a regular file")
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

    if payload.get("schema") not in ("gears-bio-lock-v1", "gears-perturb-registry-v1"):
        raise ValueError("unsupported GEARS direct_bio artifact schema")

    return _project_gears_prediction_bundle(public, payload, binding, base)


def _load_locked_predictions(path: Path, digest: str, payload: dict):
    import numpy as np

    try:
        with path.open("rb") as stream:
            checksum = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(chunk)
            if f"sha256:{checksum.hexdigest()}" != digest:
                raise ValueError("GEARS predictions_sha256 mismatch")
            # Decode from the verified handle so a path replacement cannot switch inputs.
            stream.seek(0)
            try:
                archive = np.load(stream, allow_pickle=False)
            except (ValueError, EOFError):
                raise ValueError("invalid GEARS predictions NPZ") from None
            if not isinstance(archive, np.lib.npyio.NpzFile):
                raise ValueError("invalid GEARS predictions NPZ")
            with archive:
                return _prediction_arrays(archive, payload)
    except (OSError, BadZipFile):
        raise ValueError("cannot read GEARS predictions NPZ") from None


def _prediction_arrays(archive, payload):
    import numpy as np

    try:
        mode = (
            str(archive["predictor_mode"].item())
            if "predictor_mode" in archive.files
            else "gears"
        )
        genes = [str(gene) for gene in archive["gene_names"].tolist()]
        perts = [str(pert) for pert in archive["pert_names"].tolist()]
        predictions = np.asarray(archive["pred_matrix"], dtype=np.float64)
        control = (
            archive["ctrl_mean"]
            if "ctrl_mean" in archive.files
            else payload.get("ctrl_mean")
        )
        control_mean = (
            np.asarray(control, dtype=np.float64) if control is not None else None
        )
    except (KeyError, ValueError, TypeError, OverflowError, EOFError):
        raise ValueError("invalid GEARS prediction arrays") from None
    if mode != "gears":
        raise ValueError("GEARS bundle requires predictor_mode 'gears'")
    if control_mean is None:
        raise ValueError("GEARS bundle requires ctrl_mean baseline vector")
    return genes, perts, predictions, control_mean


def _project_gears_prediction_bundle(
    public: BioPublicTask, payload: dict, binding: BoundFile, base: Path
) -> CandidateScores:
    """Project a locked GEARS expression prediction NPZ onto (candidate_ids x target_ids)."""
    import numpy as np

    root = (base / binding.path).resolve().parent
    pred_rel = payload.get("predictions_path")
    if not isinstance(pred_rel, str) or not pred_rel.strip():
        raise ValueError("GEARS bundle missing predictions_path")

    pred_path = _locked_npz_path(root, pred_rel)
    pred_digest = payload.get("predictions_sha256")
    if not isinstance(pred_digest, str) or not _PREDICTIONS_DIGEST.fullmatch(
        pred_digest
    ):
        raise ValueError("invalid GEARS predictions_sha256")
    gene_names, pert_names, pred_matrix, ctrl_mean = _load_locked_predictions(
        pred_path, pred_digest, payload
    )

    if pred_matrix.shape != (len(pert_names), len(gene_names)):
        raise ValueError("GEARS pred_matrix shape mismatch")
    if ctrl_mean.shape != (len(gene_names),):
        raise ValueError("GEARS ctrl_mean shape mismatch")
    if not (np.isfinite(pred_matrix).all() and np.isfinite(ctrl_mean).all()):
        raise ValueError("GEARS predictions or ctrl_mean contain non-finite values")

    gene_to_idx = {g: idx for idx, g in enumerate(gene_names)}
    pert_to_idx = {p: idx for idx, p in enumerate(pert_names)}
    if len(gene_to_idx) != len(gene_names) or len(pert_to_idx) != len(pert_names):
        raise ValueError("GEARS prediction axes must have unique labels")

    delta_matrix = pred_matrix - ctrl_mean[None, :]
    score_mode = str(payload.get("score_mode", "signed_delta"))
    if score_mode not in {"signed_delta", "abs_delta"}:
        raise ValueError("GEARS score_mode must be 'signed_delta' or 'abs_delta'")

    unsupported = set(public.unsupported_candidate_ids)
    try:
        unsupported_fallback = float(payload.get("unsupported_score", 0.0))
    except (ValueError, TypeError, OverflowError):
        raise ValueError("GEARS unsupported_score must be finite") from None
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
        if not math.isfinite(val):
            raise ValueError("GEARS projected score must be finite")
        rows.append(CandidateScore(pert=cand, pheno=target, hit_score=val))

    ckpt_sha = payload.get("checkpoint_sha256")
    if not isinstance(ckpt_sha, str) or not ckpt_sha.startswith("sha256:"):
        ckpt_sha = canonical_digest({"checkpoint": str(ckpt_sha or binding.sha256)})

    feature_digest = canonical_digest(gene_names)
    ctrl_digest = canonical_digest([round(float(x), 8) for x in ctrl_mean.tolist()])
    ctrl_label = str(payload.get("control_label", "ctrl"))

    try:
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
    except ValueError:
        raise ValueError("invalid GEARS bundle method or scores") from None
