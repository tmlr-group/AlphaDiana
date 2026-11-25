"""Versioned, task-bound candidate scores shared by direct Bio methods."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
Name = Annotated[str, Field(min_length=1)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
GWAS_PRIOR_MISSING_SCORE = -1.0


def require_synthetic_flag(value: object) -> Literal[True]:
    if value is not True:
        raise ValueError("synthetic must be the JSON boolean true")
    return True


SyntheticFlag = Annotated[Literal[True], BeforeValidator(require_synthetic_flag)]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )


def canonical_digest(value: object) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    return "sha256:" + hashlib.sha256(payload).hexdigest()


class BoundFile(Strict):
    path: Name
    sha256: Digest
    reference_path: Name | None = None

    def read(self, base: Path, *, max_bytes: int = 32 * 1024 * 1024) -> bytes:
        from .content import ContentReference

        if self.reference_path is None:
            raise ValueError(
                "hash-only Bio input requires an independent reference_path"
            )
        return ContentReference(
            path=self.path, reference_path=self.reference_path
        ).read(base, max_bytes=max_bytes)


class TrainExample(Strict):
    pert: Name
    pheno: Name
    mean_diff: Finite


class BioPublicTask(Strict):
    schema_version: Literal[1] = 1
    unit_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
    dataset_id: Name
    source_revision: Name
    official_split: int = Field(ge=1, le=3)
    split_digest: Digest
    task_package_digest: Digest
    cell_context: Name
    candidate_ids: tuple[Name, ...] = Field(min_length=1)
    target_ids: tuple[Name, ...] = Field(min_length=1)
    train_ids: tuple[Name, ...] = Field(min_length=1)
    train_examples: tuple[TrainExample, ...] = Field(min_length=1)
    unsupported_candidate_ids: tuple[Name, ...] = ()
    score_direction: Literal["higher_is_better"] = "higher_is_better"

    @model_validator(mode="after")
    def populations(self):
        for ids in (
            self.candidate_ids,
            self.target_ids,
            self.train_ids,
            self.unsupported_candidate_ids,
        ):
            if len(set(ids)) != len(ids):
                raise ValueError("candidate, target and population IDs must be unique")
        if set(self.candidate_ids) & set(self.train_ids):
            raise ValueError("public TRAIN and candidate populations must be disjoint")
        if not set(self.unsupported_candidate_ids) <= set(self.candidate_ids):
            raise ValueError(
                "unsupported candidates are outside the frozen candidate index"
            )
        keys = [(r.pert, r.pheno) for r in self.train_examples]
        if len(set(keys)) != len(keys) or any(
            r.pert not in self.train_ids or r.pheno not in self.target_ids
            for r in self.train_examples
        ):
            raise ValueError(
                "public TRAIN examples have invalid or duplicate identities"
            )
        if {r.pheno for r in self.train_examples} != set(self.target_ids):
            raise ValueError("public TRAIN examples must cover every target")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))

    @property
    def evaluation_index(self) -> tuple[tuple[str, str], ...]:
        return tuple((c, t) for c in self.candidate_ids for t in self.target_ids)


class BioMethod(Strict):
    kind: Literal["baseline", "state", "gears", "agent"]
    name: Name
    source_revision: Name
    checkpoint_sha256: Digest | None = None
    model_spec_digest: Digest | None = None
    readout_sha256: Digest | None = None
    feature_axis_digest: Digest | None = None
    control_digest: Digest | None = None
    control_label: Name | None = None
    predicted_cells_per_candidate: int | None = Field(default=None, gt=0)
    control_cells: int | None = Field(default=None, gt=0)
    precheck_digest: Digest | None = None
    feature_ids: tuple[Name, ...] | None = None
    precheck_decision_json: Name | None = None

    @field_validator("precheck_decision_json")
    @classmethod
    def admitted_readout_values(cls, value):
        if value is not None:
            from alphadiana.benchmarks.bio.content import read_json_values
            from alphadiana.data_preprocess.bio.state_readout_precheck import (
                StateReadoutPrecheckDecision,
            )

            read_json_values(value.encode())
            admitted = StateReadoutPrecheckDecision.model_validate_json(value)
            if (
                admitted.disposition != "Ready"
                or admitted.publication_status != "published"
            ):
                raise ValueError(
                    "STATE method must retain a published Ready precheck decision"
                )
            return admitted.model_dump_json()
        return value

    @model_validator(mode="after")
    def state_identity(self):
        if self.kind == "state" and any(
            getattr(self, name) is None
            for name in (
                "checkpoint_sha256",
                "model_spec_digest",
                "readout_sha256",
                "feature_axis_digest",
                "control_digest",
                "control_label",
                "predicted_cells_per_candidate",
                "control_cells",
            )
        ):
            raise ValueError("STATE scores require complete frozen method identities")
        if self.kind == "gears" and any(
            getattr(self, name) is None
            for name in (
                "checkpoint_sha256",
                "feature_axis_digest",
                "control_digest",
                "control_label",
            )
        ):
            raise ValueError(
                "GEARS scores require checkpoint_sha256, feature_axis_digest, control_digest, and control_label"
            )
        return self


class CellOracleMethod(Strict):
    kind: Literal["celloracle"] = "celloracle"
    name: Literal["constructed_celloracle_grn_ridge"] = (
        "constructed_celloracle_grn_ridge"
    )
    source_revision: Name
    base_grn_sha256: Digest
    readout_sha256: Digest
    feature_axis_digest: Digest
    control_digest: Digest
    control_label: Name
    control_cells: int = Field(gt=0)
    ridge_alpha: Finite = Field(gt=0)
    propagation_steps: int = Field(ge=1, le=20)


class GwasPriorMethod(Strict):
    kind: Literal["gwas_prior"] = "gwas_prior"
    name: Literal["gwas_prior"] = "gwas_prior"
    source_revision: Name
    evidence_sha256: Digest
    synthetic: SyntheticFlag = True
    covered_candidates_by_target: dict[Name, Annotated[int, Field(ge=0)]]


class CandidateScore(Strict):
    pert: Name
    pheno: Name
    hit_score: Finite


class CandidateScores(Strict):
    schema_version: Literal[1] = 1
    protocol: Literal["bio.candidate_scores.v1"] = "bio.candidate_scores.v1"
    task_digest: Digest
    candidate_ids: tuple[Name, ...]
    target_ids: tuple[Name, ...]
    method: BioMethod | CellOracleMethod | GwasPriorMethod = Field(discriminator="kind")
    scores: tuple[CandidateScore, ...]

    def submission(self, task: BioPublicTask):
        from alphadiana.scorer.bio import RankingSubmission

        if (
            self.task_digest != task.digest
            or self.candidate_ids != task.candidate_ids
            or self.target_ids != task.target_ids
        ):
            raise ValueError(
                "score artifact task or ordered candidate/target binding mismatch"
            )
        if tuple((r.pert, r.pheno) for r in self.scores) != task.evaluation_index:
            raise ValueError(
                "score artifact must exactly cover the ordered frozen index"
            )
        if self.method.kind == "gwas_prior":
            coverage = dict.fromkeys(task.target_ids, 0)
            for row in self.scores:
                if row.hit_score == GWAS_PRIOR_MISSING_SCORE:
                    continue
                if not 0.0 <= row.hit_score <= 1.0:
                    raise ValueError(
                        "GWAS prior scores require missing or [0,1] evidence"
                    )
                coverage[row.pheno] += 1
            if coverage != self.method.covered_candidates_by_target:
                raise ValueError("GWAS prior coverage does not match candidate scores")
        return RankingSubmission.validate(
            [r.model_dump() for r in self.scores], task.evaluation_index
        )


def train_mean_scores(task: BioPublicTask) -> CandidateScores:
    """One deterministic baseline over public TRAIN examples; no target labels."""
    means = {}
    for target in task.target_ids:
        values = [r.mean_diff for r in task.train_examples if r.pheno == target]
        means[target] = sum(values) / len(values)
    return CandidateScores(
        task_digest=task.digest,
        candidate_ids=task.candidate_ids,
        target_ids=task.target_ids,
        method=BioMethod(
            kind="baseline", name="train_mean", source_revision="train-mean-v1"
        ),
        scores=tuple(
            CandidateScore(pert=c, pheno=t, hit_score=means[t])
            for c, t in task.evaluation_index
        ),
    )


SCHEMA_MODELS = {
    "bio_public_task": BioPublicTask,
    "bio_candidate_scores": CandidateScores,
}
