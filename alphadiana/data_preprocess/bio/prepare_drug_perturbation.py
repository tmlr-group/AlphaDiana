"""Freeze a label-safe drug-perturbation reliability task from Tahoe outputs."""

from __future__ import annotations

import ast
import hashlib
import math
from dataclasses import dataclass
from numbers import Real
from pathlib import Path

TAHOE_METADATA_SOURCE = "tahoebio/Tahoe-100M:metadata"
STATE_TAHOE_REVISION = "arcinstitute/ST-HVG-Tahoe@ca6b751972493f8448e3256d1340ae70ad43e1e7"


@dataclass(frozen=True, slots=True)
class DrugCandidate:
    """One public compound-dose condition in the frozen STATE vocabulary."""

    candidate_id: str
    compound: str
    dose_um: float
    perturbation_label: str
    canonical_smiles: str | None
    pubchem_cid: int | None

    def __post_init__(self) -> None:
        for field_name in ("candidate_id", "compound", "perturbation_label"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if (
            isinstance(self.dose_um, bool)
            or not isinstance(self.dose_um, Real)
            or not math.isfinite(self.dose_um)
            or self.dose_um <= 0.0
        ):
            raise ValueError("dose_um must be finite and positive")
        if self.canonical_smiles is not None and (
            not isinstance(self.canonical_smiles, str) or not self.canonical_smiles.strip()
        ):
            raise ValueError("canonical_smiles must be null or non-empty")
        if self.pubchem_cid is not None and (
            isinstance(self.pubchem_cid, bool)
            or not isinstance(self.pubchem_cid, int)
            or self.pubchem_cid <= 0
        ):
            raise ValueError("pubchem_cid must be positive when present")


@dataclass(frozen=True, slots=True)
class StateDrugEvidence:
    """Label-free features computed by the released STATE-Tahoe model."""

    candidate_id: str
    predicted_de_count: int
    predicted_effect_rms: float
    predicted_effect_abs_mean: float
    predicted_top50_abs_mean: float

    def __post_init__(self) -> None:
        if not isinstance(self.candidate_id, str) or not self.candidate_id.strip():
            raise ValueError("candidate_id must be a non-empty string")
        if (
            isinstance(self.predicted_de_count, bool)
            or not isinstance(self.predicted_de_count, int)
            or self.predicted_de_count < 0
        ):
            raise ValueError("predicted_de_count must be non-negative")
        for field_name in (
            "predicted_effect_rms",
            "predicted_effect_abs_mean",
            "predicted_top50_abs_mean",
        ):
            value = getattr(self, field_name)
            if not math.isfinite(value) or value < 0.0:
                raise ValueError(f"{field_name} must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class DrugPerturbationTask:
    """Public task material; measured response losses are deliberately absent."""

    task_id: str
    context: str
    model_revision: str
    metadata_source: str
    model_artifact_sha256: str
    source_frame_sha256: str
    metadata_sha256: str
    candidates: tuple[DrugCandidate, ...]
    state_evidence: tuple[StateDrugEvidence, ...]
    verification_budget_fraction: float = 0.05

    def __post_init__(self) -> None:
        if (
            not isinstance(self.task_id, str)
            or not self.task_id.strip()
            or not isinstance(self.context, str)
            or not self.context.strip()
            or not isinstance(self.model_revision, str)
            or not self.model_revision.strip()
            or not isinstance(self.metadata_source, str)
            or not self.metadata_source.strip()
        ):
            raise ValueError(
                "task ID, context, model revision, and metadata source must be non-empty"
            )
        if not self.candidates:
            raise ValueError("drug task must contain candidates")
        if any(not isinstance(row, DrugCandidate) for row in self.candidates):
            raise TypeError("candidates must contain DrugCandidate values")
        if any(not isinstance(row, StateDrugEvidence) for row in self.state_evidence):
            raise TypeError("state_evidence must contain StateDrugEvidence values")
        ids = tuple(row.candidate_id for row in self.candidates)
        if len(set(ids)) != len(ids):
            raise ValueError("drug task candidate IDs must be unique")
        if ids != tuple(row.candidate_id for row in self.state_evidence):
            raise ValueError("STATE evidence must exactly follow the frozen candidate order")
        for digest in (
            self.model_artifact_sha256,
            self.source_frame_sha256,
            self.metadata_sha256,
        ):
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
                raise ValueError("task provenance requires lowercase SHA-256 digests")
        if (
            isinstance(self.verification_budget_fraction, bool)
            or not isinstance(self.verification_budget_fraction, Real)
            or not math.isfinite(self.verification_budget_fraction)
            or not 0.0 < self.verification_budget_fraction <= 1.0
        ):
            raise ValueError("verification_budget_fraction must be in (0, 1]")


@dataclass(frozen=True, slots=True)
class DrugPerturbationLabels:
    """Evaluator-only truth for prioritizing unreliable VC predictions."""

    task_id: str
    model_failure: tuple[bool, ...]
    state_mse_delta: tuple[float, ...]
    no_change_mse_delta: tuple[float, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("task_id must be non-empty")
        if any(not isinstance(value, bool) for value in self.model_failure):
            raise TypeError("model_failure must contain bool values")
        lengths = {
            len(self.model_failure),
            len(self.state_mse_delta),
            len(self.no_change_mse_delta),
        }
        if lengths == {0} or len(lengths) != 1:
            raise ValueError("private drug labels must be non-empty and aligned")
        if any(
            not math.isfinite(value) or value < 0.0
            for value in (*self.state_mse_delta, *self.no_change_mse_delta)
        ):
            raise ValueError("private drug losses must be finite and non-negative")


def prepare_drug_perturbation_task(
    *,
    state_results: Path,
    drug_metadata: Path,
    model_artifact: Path,
    context: str,
    task_id: str | None = None,
) -> tuple[DrugPerturbationTask, DrugPerturbationLabels]:
    """Load official STATE-Tahoe summaries and split public evidence from truth.

    A hidden positive is a condition where the released STATE prediction is no
    better than the no-change baseline on measured differential expression.
    Ranking these positives allocates a limited verification budget to virtual-
    cell predictions that most need experimental or secondary-model review.
    """

    import pandas as pd

    for path in (state_results, drug_metadata, model_artifact):
        if not path.is_file():
            raise FileNotFoundError(f"required drug-task input is missing: {path}")
    if not isinstance(context, str) or not context.strip():
        raise ValueError("context must be a non-empty string")

    frame = pd.read_csv(state_results)
    required_results = {
        "context",
        "perturbation",
        "predicted_de_count",
        "predicted_effect_rms",
        "predicted_effect_abs_mean",
        "predicted_top50_abs_mean",
        "state_mse_delta",
        "floor_mse_delta",
    }
    missing = required_results.difference(frame.columns)
    if missing:
        raise ValueError(f"STATE-Tahoe results lack columns: {sorted(missing)!r}")
    selected = frame.loc[frame["context"].astype(str) == context].copy()
    if selected.empty:
        raise ValueError(f"STATE-Tahoe results contain no context {context!r}")

    metadata = pd.read_parquet(drug_metadata)
    required_metadata = {"drug", "canonical_smiles", "pubchem_cid"}
    missing = required_metadata.difference(metadata.columns)
    if missing:
        raise ValueError(f"Tahoe metadata lack columns: {sorted(missing)!r}")
    if metadata["drug"].isna().any() or (metadata["drug"].astype(str).str.strip() == "").any():
        raise ValueError("Tahoe metadata contain an empty drug name")
    if metadata["drug"].astype(str).duplicated().any():
        raise ValueError("Tahoe metadata contain duplicate drug names")
    metadata_by_drug = metadata.set_index(metadata["drug"].astype(str))

    parsed = [_parse_perturbation(value) for value in selected["perturbation"]]
    selected["compound"] = [value[0] for value in parsed]
    selected["dose_um"] = [value[1] for value in parsed]
    if selected[["compound", "dose_um"]].duplicated().any():
        raise ValueError("STATE-Tahoe results contain duplicate compound-dose rows")
    missing_compounds = sorted(set(selected["compound"]) - set(metadata_by_drug.index))
    if missing_compounds:
        raise ValueError(f"Tahoe metadata miss compounds: {missing_compounds[:5]!r}")
    selected.sort_values(["compound", "dose_um"], kind="stable", inplace=True)

    candidates: list[DrugCandidate] = []
    evidence: list[StateDrugEvidence] = []
    failures: list[bool] = []
    state_losses: list[float] = []
    floor_losses: list[float] = []
    for row in selected.itertuples(index=False):
        metadata_row = metadata_by_drug.loc[row.compound]
        candidate_id = _candidate_id(row.compound, float(row.dose_um))
        smiles = _optional_string(metadata_row["canonical_smiles"])
        pubchem = metadata_row["pubchem_cid"]
        pubchem_cid = None if pd.isna(pubchem) else _positive_integer(pubchem, "pubchem_cid")
        candidates.append(
            DrugCandidate(
                candidate_id=candidate_id,
                compound=row.compound,
                dose_um=float(row.dose_um),
                perturbation_label=str(row.perturbation),
                canonical_smiles=smiles,
                pubchem_cid=pubchem_cid,
            )
        )
        evidence.append(
            StateDrugEvidence(
                candidate_id=candidate_id,
                predicted_de_count=_nonnegative_integer(
                    row.predicted_de_count, "predicted_de_count"
                ),
                predicted_effect_rms=_finite(row.predicted_effect_rms, "predicted_effect_rms"),
                predicted_effect_abs_mean=_finite(
                    row.predicted_effect_abs_mean, "predicted_effect_abs_mean"
                ),
                predicted_top50_abs_mean=_finite(
                    row.predicted_top50_abs_mean, "predicted_top50_abs_mean"
                ),
            )
        )
        state_loss = _nonnegative(row.state_mse_delta, "state_mse_delta")
        floor_loss = _nonnegative(row.floor_mse_delta, "floor_mse_delta")
        state_losses.append(state_loss)
        floor_losses.append(floor_loss)
        failures.append(state_loss >= floor_loss)

    resolved_task_id = task_id or f"tahoe-state-reliability:{context}"
    task = DrugPerturbationTask(
        task_id=resolved_task_id,
        context=context,
        model_revision=STATE_TAHOE_REVISION,
        metadata_source=TAHOE_METADATA_SOURCE,
        model_artifact_sha256=_sha256(model_artifact),
        source_frame_sha256=_sha256(state_results),
        metadata_sha256=_sha256(drug_metadata),
        candidates=tuple(candidates),
        state_evidence=tuple(evidence),
    )
    labels = DrugPerturbationLabels(
        task_id=resolved_task_id,
        model_failure=tuple(failures),
        state_mse_delta=tuple(state_losses),
        no_change_mse_delta=tuple(floor_losses),
    )
    return task, labels


def _parse_perturbation(value: object) -> tuple[str, float]:
    try:
        parsed = ast.literal_eval(str(value))
    except (SyntaxError, ValueError) as error:
        raise ValueError("invalid Tahoe perturbation label") from error
    if (
        not isinstance(parsed, list)
        or len(parsed) != 1
        or not isinstance(parsed[0], tuple)
        or len(parsed[0]) != 3
        or str(parsed[0][2]).lower() != "um"
    ):
        raise ValueError("Tahoe perturbation must be one (compound, dose, uM) tuple")
    compound = str(parsed[0][0]).strip()
    raw_dose = parsed[0][1]
    if isinstance(raw_dose, bool) or not isinstance(raw_dose, Real):
        raise ValueError("Tahoe dose must be numeric")
    dose = float(raw_dose)
    if not compound or not math.isfinite(dose) or dose <= 0.0:
        raise ValueError("Tahoe compound and dose must be valid")
    return compound, dose


def _candidate_id(compound: str, dose_um: float) -> str:
    return f"{compound}::{format(dose_um, '.12g')}uM"


def _finite(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be numeric")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def _nonnegative(value: object, name: str) -> float:
    result = _finite(value, name)
    if result < 0.0:
        raise ValueError(f"{name} must be non-negative")
    return result


def _optional_string(value: object) -> str | None:
    import pandas as pd

    if pd.isna(value):
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("canonical_smiles must be null or a non-empty string")
    return value.strip()


def _nonnegative_integer(value: object, name: str) -> int:
    result = _nonnegative(value, name)
    if not result.is_integer():
        raise ValueError(f"{name} must be an integer")
    return int(result)


def _positive_integer(value: object, name: str) -> int:
    result = _nonnegative_integer(value, name)
    if result == 0:
        raise ValueError(f"{name} must be positive")
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


__all__ = [
    "STATE_TAHOE_REVISION",
    "TAHOE_METADATA_SOURCE",
    "DrugCandidate",
    "DrugPerturbationLabels",
    "DrugPerturbationTask",
    "StateDrugEvidence",
    "prepare_drug_perturbation_task",
]
