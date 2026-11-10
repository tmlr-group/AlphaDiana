"""Saved readout admission decisions; loading a decision never evaluates a model.

The evaluator consumes explicit, already saved TRAIN-held-out arrays. Scientific
packages are imported only by evaluation, not by the decision/binding reader.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal
from zipfile import BadZipFile

from pydantic import BaseModel, ConfigDict, Field, model_validator

Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
Name = Annotated[str, Field(min_length=1)]
Correlation = Annotated[float, Field(ge=-1, le=1)]


def canonical_digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        value = (
            hashlib.file_digest(stream, "sha256")
            if hasattr(hashlib, "file_digest")
            else None
        )
        if value is None:  # Python 3.10
            value = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                value.update(chunk)
    return "sha256:" + value.hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, allow_inf_nan=False
    )


class EvidenceFile(Strict):
    path: Name
    sha256: Digest


class StateReadoutBinding(Strict):
    task_id: Name
    task_package_digest: Digest
    split_digest: Digest
    model_spec_digest: Digest
    checkpoint_sha256: Digest
    readout_sha256: Digest
    feature_ids: tuple[Name, ...] = Field(min_length=1)
    cell_context: Name
    control_label: Name
    control_sha256: Digest
    predicted_cells_per_candidate: int = Field(gt=0)
    control_cells: int = Field(gt=0)

    @model_validator(mode="after")
    def unique_features(self):
        if len(set(self.feature_ids)) != len(self.feature_ids):
            raise ValueError("duplicate feature IDs")
        return self


class StateReadoutPrecheckSpec(Strict):
    schema_version: Literal[1] = 1
    profile: Literal["custom", "k562-state64-ridge100-v1"] = "custom"
    binding: StateReadoutBinding
    train_ids: tuple[Name, ...] = Field(min_length=1)
    fit_ids: tuple[Name, ...] = Field(min_length=1)
    tune_ids: tuple[Name, ...] = Field(min_length=1)
    validation_ids: tuple[Name, ...] = Field(min_length=2)
    target_ids: tuple[Name, ...] = Field(min_length=1)
    target_meaning: Name
    target_units: Name
    score_direction: Literal["larger_is_more_positive"]
    selection_locked_before_validation: Literal[True]
    partition_seed: int = Field(ge=0)
    selection_lock: EvidenceFile
    mapper: EvidenceFile
    predictions: EvidenceFile | None
    targets: EvidenceFile | None
    metric: Literal["macro_spearman", "macro_pearson"] = "macro_spearman"
    minimum_metric: float = 0.0
    parity_atol: float = Field(default=1e-6, ge=0)

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class StateReadoutPrecheckDecision(Strict):
    schema_version: Literal[1] = 1
    spec: StateReadoutPrecheckSpec
    spec_digest: Digest
    disposition: Literal["Ready", "Not ready", "Inconclusive"]
    reasons: tuple[Name, ...]
    evidence_digests: dict[str, Digest]
    correlations: dict[str, Correlation] = Field(default_factory=dict)
    macro_metric: Correlation | None = None
    maximum_absolute_error: float | None = Field(default=None, ge=0)

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))

    @model_validator(mode="after")
    def result_is_consistent(self):
        if self.spec_digest != self.spec.digest:
            raise ValueError("decision specification digest mismatch")
        expected = {
            name: ref.sha256
            for name in ("selection_lock", "mapper", "predictions", "targets")
            if (ref := getattr(self.spec, name)) is not None
        }
        if not set(self.evidence_digests) <= set(expected) or any(
            value != expected[name] for name, value in self.evidence_digests.items()
        ):
            raise ValueError("decision evidence digest mismatch")
        if self.disposition == "Ready":
            if (
                self.reasons
                or set(self.evidence_digests)
                != {"selection_lock", "mapper", "predictions", "targets"}
                or set(self.correlations) != set(self.spec.target_ids)
                or self.macro_metric is None
                or self.macro_metric <= self.spec.minimum_metric
                or self.maximum_absolute_error is None
                or self.maximum_absolute_error > self.spec.parity_atol
                or abs(
                    sum(self.correlations.values()) / len(self.correlations)
                    - self.macro_metric
                )
                > 1e-12
            ):
                raise ValueError(
                    "Ready requires complete passing parity and held-out evidence"
                )
            validate_spec(self.spec)
        elif not self.reasons:
            raise ValueError("non-Ready decisions require a reason")
        return self


def validate_spec(spec: StateReadoutPrecheckSpec) -> None:
    """Check scientific membership and profile requirements without reading labels."""
    for name in ("train_ids", "fit_ids", "tune_ids", "validation_ids", "target_ids"):
        ids = getattr(spec, name)
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate {name}")
    fit, tune, validation = map(set, (spec.fit_ids, spec.tune_ids, spec.validation_ids))
    if fit & tune or fit & validation or tune & validation:
        raise ValueError("fit, tune and validation membership must be disjoint")
    if not (fit | tune | validation) <= set(spec.train_ids):
        raise ValueError("precheck membership must lie entirely in official TRAIN")
    if spec.mapper.sha256 != spec.binding.readout_sha256:
        raise ValueError("mapper identity does not match binding")
    if spec.profile == "k562-state64-ridge100-v1":
        _validate_k562(spec)


def _validate_k562(spec: StateReadoutPrecheckSpec) -> None:
    """The first task's constants stay out of the reusable evaluation path."""
    b = spec.binding
    if (
        b.task_id != "replogle_k562_essential_full-seed1"
        or b.cell_context != "k562"
        or b.control_label != "non-targeting"
        or b.predicted_cells_per_candidate != 64
        or b.control_cells != 64
        or len(b.feature_ids) != 2000
        or tuple(map(len, (spec.fit_ids, spec.tune_ids, spec.validation_ids)))
        != (686, 229, 229)
        or len(spec.target_ids) != 50
        or b.checkpoint_sha256
        != "sha256:ca790099b46a87999bd030af24805cd48f8601b3d5eb17724ea4335dad3d7d60"
        or b.readout_sha256
        != "sha256:436126b66f4a119396d462a2e391f1a813fea0a19f6b86f0f8220635cacbff78"
        or spec.metric != "macro_spearman"
        or spec.minimum_metric != 0.0
        or spec.parity_atol != 1e-6
        or spec.target_meaning != "signed Hallmark mean_diff"
        or spec.partition_seed != 42
        or set(spec.train_ids)
        != set(spec.fit_ids + spec.tune_ids + spec.validation_ids)
    ):
        raise ValueError(
            "K562 STATE64/Ridge100 task does not match the declared first-task binding"
        )
    if spec.predictions is not None and spec.predictions.sha256 != (
        "sha256:09715f130202af318863708d7338f55dc4a53793af60bba39b396d67b250aa0b"
    ):
        raise ValueError("K562 validation prediction identity mismatch")


def _evidence_bytes(ref: EvidenceFile, base: Path) -> bytes:
    payload = (base / ref.path).read_bytes()
    if "sha256:" + hashlib.sha256(payload).hexdigest() != ref.sha256:
        raise ValueError("changed evidence: " + ref.path)
    return payload


def _measure(spec: StateReadoutPrecheckSpec, payloads: dict[str, bytes]):
    from io import BytesIO

    import numpy as np
    from scipy.stats import pearsonr, spearmanr

    from .target_scoring import score_arrays

    mapper = json.loads(payloads["mapper"])
    if not isinstance(mapper, dict):
        raise ValueError("mapper evidence must be a JSON object")
    b = spec.binding
    lock = json.loads(payloads["selection_lock"])
    if not isinstance(lock, dict):
        raise ValueError("selection lock evidence must be a JSON object")
    expected_lock = {
        "schema_version": 1,
        "fit_ids": list(spec.fit_ids),
        "tune_ids": list(spec.tune_ids),
        "validation_ids": list(spec.validation_ids),
        "partition_seed": spec.partition_seed,
        "mapper_sha256": spec.mapper.sha256,
        "predictions_sha256": spec.predictions.sha256,
        "selection_locked_before_validation": True,
    }
    if any(lock.get(key) != value for key, value in expected_lock.items()):
        raise ValueError(
            "saved selection lock does not match the frozen partition and artifacts"
        )
    if (
        mapper.get("schema_version") != 1
        or not isinstance(mapper.get("mappings"), dict)
        or mapper.get("feature_ids") != list(b.feature_ids)
        or mapper.get("train_candidate_ids") != list(spec.fit_ids)
        or set(mapper.get("mappings", {})) != set(spec.target_ids)
        or mapper.get("refit") is not False
        or mapper.get("unit_id") != b.task_id
        or mapper.get("task_package_digest") != b.task_package_digest
        or mapper.get("split_digest") != b.split_digest
        or mapper.get("model_spec_digest") != b.model_spec_digest
    ):
        raise ValueError("frozen mapper task, fit membership or axes do not match")
    with np.load(BytesIO(payloads["predictions"]), allow_pickle=False) as data:
        expected = {
            "candidate_ids": list(spec.validation_ids),
            "feature_ids": list(b.feature_ids),
            "checkpoint_sha256": b.checkpoint_sha256,
            "cell_context": b.cell_context,
            "control_label": b.control_label,
            "control_sha256": b.control_sha256,
        }
        if any(data[key].tolist() != value for key, value in expected.items()):
            raise ValueError(
                "prediction candidate, feature, checkpoint or control alignment"
            )
        cells = np.asarray(data["cells"], dtype=float)
        controls = np.asarray(data["controls"], dtype=float)
    if (
        cells.shape
        != (
            len(spec.validation_ids),
            b.predicted_cells_per_candidate,
            len(b.feature_ids),
        )
        or controls.shape != (b.control_cells, len(b.feature_ids))
        or not np.isfinite(cells).all()
        or not np.isfinite(controls).all()
    ):
        raise ValueError("prediction sampling, coverage or finite-value check failed")
    with np.load(BytesIO(payloads["targets"]), allow_pickle=False) as data:
        if (
            data["candidate_ids"].tolist() != list(spec.validation_ids)
            or data["target_ids"].tolist() != list(spec.target_ids)
            or data["task_package_digest"].item() != b.task_package_digest
            or data["split_digest"].item() != b.split_digest
        ):
            raise ValueError("held-out target identity or order mismatch")
        targets = np.asarray(data["values"], dtype=float)
    if (
        targets.shape != (len(spec.validation_ids), len(spec.target_ids))
        or not np.isfinite(targets).all()
    ):
        raise ValueError("held-out targets must have complete finite coverage")
    means, control = cells.mean(axis=1), controls.mean(axis=0)
    correlations, parity = {}, 0.0
    correlation = spearmanr if spec.metric == "macro_spearman" else pearsonr
    for column, name in enumerate(spec.target_ids):
        mapping = {**mapper["mappings"][name], "feature_ids": list(b.feature_ids)}
        scores = score_arrays(means, control, mapping)
        # Independent per-candidate reconstruction detects mapper application drift.
        reconstructed = np.asarray(
            [
                sum(
                    (float(row[i]) - float(control[i])) * float(coefficient)
                    for i, coefficient in enumerate(mapping["coefficients"])
                )
                + float(mapping["intercept"])
                for row in means
            ]
        )
        parity = max(parity, float(np.max(np.abs(scores - reconstructed))))
        if not np.isfinite(parity):
            raise ValueError("nonfinite independent score reconstruction")
        if np.ptp(scores) == 0 or np.ptp(targets[:, column]) == 0:
            raise ValueError("undefined held-out correlation: " + name)
        value = float(correlation(scores, targets[:, column]).statistic)
        if not np.isfinite(value):
            raise ValueError("undefined held-out correlation: " + name)
        correlations[name] = value
    return correlations, sum(correlations.values()) / len(correlations), parity


def evaluate_precheck(
    spec: StateReadoutPrecheckSpec, *, base: Path
) -> StateReadoutPrecheckDecision:
    """Evaluate saved evidence only. No fit, prediction generation or TEST loading."""
    evidence, payloads, missing = {}, {}, []
    correlations, macro, parity = {}, None, None
    try:
        validate_spec(spec)
        for name in ("selection_lock", "mapper", "predictions", "targets"):
            ref = getattr(spec, name)
            if ref is None:
                missing.append(name)
                continue
            try:
                payloads[name] = _evidence_bytes(ref, base)
            except FileNotFoundError:
                missing.append(name)
                continue
            evidence[name] = ref.sha256
        if missing:
            disposition, reasons = (
                "Inconclusive",
                ("missing evidence: " + ", ".join(missing),),
            )
        else:
            correlations, macro, parity = _measure(spec, payloads)
            reasons = tuple(
                text
                for failed, text in (
                    (
                        parity > spec.parity_atol,
                        "score reconstruction exceeds parity tolerance",
                    ),
                    (
                        macro <= spec.minimum_metric,
                        "held-out metric does not exceed the task threshold",
                    ),
                )
                if failed
            )
            disposition = "Not ready" if reasons else "Ready"
    except ImportError as exc:
        disposition, reasons = (
            "Inconclusive",
            (
                "evaluation dependencies unavailable; install alphadiana[bio]: "
                + str(exc),
            ),
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        IndexError,
        BadZipFile,
        EOFError,
    ) as exc:
        disposition, reasons = "Not ready", (str(exc) or type(exc).__name__,)
    return StateReadoutPrecheckDecision(
        spec=spec,
        spec_digest=spec.digest,
        disposition=disposition,
        reasons=reasons,
        evidence_digests=evidence,
        correlations=correlations,
        macro_metric=macro,
        maximum_absolute_error=parity,
    )


def load_precheck_decision(
    path: Path,
    *,
    expected_sha256: str,
    expected_spec: StateReadoutPrecheckSpec,
    expected_binding: StateReadoutBinding,
    evidence_base: Path,
) -> StateReadoutPrecheckDecision:
    """Read-only admission: bytes, binding, disposition and evidence hashes only."""
    payload = path.read_bytes()
    if "sha256:" + hashlib.sha256(payload).hexdigest() != expected_sha256:
        raise ValueError("saved precheck decision bytes changed")
    decision = StateReadoutPrecheckDecision.model_validate_json(payload)
    if decision.spec != expected_spec or decision.spec.binding != expected_binding:
        raise ValueError("saved precheck decision binding mismatch")
    if decision.disposition != "Ready":
        raise ValueError("saved precheck decision is " + decision.disposition)
    for name in ("selection_lock", "mapper", "predictions", "targets"):
        ref = getattr(expected_spec, name)
        if ref is None:
            raise ValueError("saved precheck decision has missing evidence")
        if file_digest(evidence_base / ref.path) != ref.sha256:
            raise ValueError("saved precheck evidence changed: " + name)
    return decision


def save_precheck_run(decision: StateReadoutPrecheckDecision, directory: Path) -> None:
    """Publish each attempt once; the decision is written last as the commit marker."""
    directory.mkdir(parents=True, exist_ok=False)
    values = {
        "config.json": decision.spec.model_dump(mode="json"),
        "metrics.json": {
            "correlations": decision.correlations,
            "macro_metric": decision.macro_metric,
            "maximum_absolute_error": decision.maximum_absolute_error,
        },
        "run.json": {
            "schema_version": 1,
            "disposition": decision.disposition,
            "spec_digest": decision.spec_digest,
            "decision_digest": decision.digest,
            "evidence_digests": decision.evidence_digests,
        },
        "decision.json": decision.model_dump(mode="json"),
    }
    for name, value in values.items():
        destination = directory / name
        temporary = destination.with_suffix(".tmp")
        temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
        temporary.replace(destination)


SCHEMA_MODELS = {
    "state_readout_precheck_spec": StateReadoutPrecheckSpec,
    "state_readout_precheck_decision": StateReadoutPrecheckDecision,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument(
        "--out", type=Path, required=True, help="new series/version/run directory"
    )
    args = parser.parse_args()
    try:
        spec = StateReadoutPrecheckSpec.model_validate_json(args.spec.read_bytes())
    except (ValueError, OSError) as exc:
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "run.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "status": "invalid_specification",
                    "reason": str(exc),
                }
            )
            + "\n"
        )
        return 2
    decision = evaluate_precheck(spec, base=args.spec.resolve().parent)
    save_precheck_run(decision, args.out)
    print(
        json.dumps(
            {"disposition": decision.disposition, "decision_digest": decision.digest}
        )
    )
    return 0 if decision.disposition == "Ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
