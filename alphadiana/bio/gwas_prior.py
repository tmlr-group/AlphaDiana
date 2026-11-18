"""Project synthetic trait-level L2G evidence onto a public PerturbHD task."""

from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, field_validator

from .score_artifact import (
    GWAS_PRIOR_MISSING_SCORE,
    BioPublicTask,
    BoundFile,
    CandidateScore,
    CandidateScores,
    Digest,
    Finite,
    GwasPriorMethod,
    Name,
    Strict,
)


class LocusEvidence(Strict):
    locus_id: Name
    trait_id: Name
    candidate_id: Name
    score: Finite = Field(ge=0, le=1)


class SyntheticGwasPrior(Strict):
    schema_version: Literal[1] = 1
    synthetic: Literal[True]
    task_digest: Digest
    source_revision: Name
    trait_by_target: dict[Name, Name] = Field(min_length=1)
    evidence: tuple[LocusEvidence, ...] = Field(min_length=1)

    @field_validator("synthetic", mode="before")
    @classmethod
    def explicit_synthetic_flag(cls, value: object) -> Literal[True]:
        if value is not True:
            raise ValueError("synthetic must be the JSON boolean true")
        return True


def gwas_prior_scores(
    public: BioPublicTask, binding: BoundFile, base: Path
) -> CandidateScores:
    """Use the maximum supplied L2G score; keep absent evidence tied below zero."""
    payload = binding.read(base)
    try:
        prior = SyntheticGwasPrior.model_validate_json(payload)
    except ValidationError as exc:
        raise ValueError("invalid synthetic GWAS prior evidence") from exc
    if prior.task_digest != public.digest:
        raise ValueError("GWAS prior task digest does not match the selected Bio task")
    if not prior.trait_by_target.keys() <= set(public.target_ids):
        raise ValueError("GWAS prior maps a target outside the task")

    candidates = set(public.candidate_ids)
    traits = set(prior.trait_by_target.values())
    scores_by_trait: dict[str, dict[str, float]] = {trait: {} for trait in traits}
    seen: set[tuple[str, str, str]] = set()
    for row in prior.evidence:
        if row.trait_id not in traits or row.candidate_id not in candidates:
            raise ValueError(
                "GWAS prior evidence contains an unmapped trait or candidate"
            )
        key = (row.locus_id, row.trait_id, row.candidate_id)
        if key in seen:
            raise ValueError(
                "GWAS prior contains duplicate locus/trait/candidate evidence"
            )
        seen.add(key)
        scores = scores_by_trait[row.trait_id]
        scores[row.candidate_id] = max(
            scores.get(row.candidate_id, row.score), row.score
        )
    by_target = {
        target: scores_by_trait.get(prior.trait_by_target.get(target, ""), {})
        for target in public.target_ids
    }
    return CandidateScores(
        task_digest=public.digest,
        candidate_ids=public.candidate_ids,
        target_ids=public.target_ids,
        method=GwasPriorMethod(
            source_revision=prior.source_revision,
            evidence_sha256=binding.sha256,
            covered_candidates_by_target={
                target: len(scores) for target, scores in by_target.items()
            },
        ),
        scores=tuple(
            CandidateScore(
                pert=candidate,
                pheno=target,
                hit_score=by_target[target].get(candidate, GWAS_PRIOR_MISSING_SCORE),
            )
            for candidate, target in public.evaluation_index
        ),
    )
