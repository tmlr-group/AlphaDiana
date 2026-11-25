"""Saved readout admission decisions; loading a decision never evaluates a model.

The evaluator consumes explicit, already saved TRAIN-held-out arrays. Scientific
packages are imported only by evaluation, not by the decision/binding reader.
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Annotated, Literal
from zipfile import BadZipFile

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    field_validator,
    model_validator,
)

from alphadiana.benchmarks.bio.content import (
    ContentReference as EvidenceFile,
)
from alphadiana.benchmarks.bio.content import (
    read_json_values as _json_values,
)
from alphadiana.benchmarks.bio.content import (
    require_json_content,
)
from alphadiana.benchmarks.bio.content import (
    same_json_values as _same_values,
)
from alphadiana.benchmarks.bio.score_artifact import canonical_digest

Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
Name = Annotated[str, Field(min_length=1)]
Correlation = Annotated[float, Field(ge=-1, le=1)]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )


def _provided_fields_match(provided, normalized):
    if isinstance(provided, dict) and isinstance(normalized, dict):
        return all(
            key in normalized and _provided_fields_match(value, normalized[key])
            for key, value in provided.items()
        )
    return _same_values(provided, normalized)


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
    schema_version: Literal[2] = 2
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
    profile_reference: Name | None = None

    @classmethod
    def model_validate_json(cls, json_data, **kwargs):
        model = super().model_validate_json(json_data, **kwargs)
        raw = json_data.encode() if isinstance(json_data, str) else json_data
        if not _provided_fields_match(
            _json_values(raw), _json_values(model.model_dump_json().encode())
        ):
            raise ValueError("specification JSON values lose type or numeric precision")
        return model

    @field_validator("selection_locked_before_validation", mode="before")
    @classmethod
    def explicit_selection_chronology(cls, value):
        if value is not True:
            raise ValueError("selection chronology must be explicitly true")
        return value

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class StateReadoutPrecheckDecision(Strict):
    schema_version: Literal[2] = 2
    evaluation_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    publication_status: Literal["evaluated", "published"] = "evaluated"
    spec: StateReadoutPrecheckSpec
    disposition: Literal["Ready", "Not ready", "Inconclusive"]
    reasons: tuple[Name, ...]
    evidence_files: dict[str, EvidenceFile]
    evidence_archive: dict[str, Name] = Field(default_factory=dict)
    _evaluated_payloads: dict[str, bytes] = PrivateAttr(default_factory=dict)
    correlations: dict[str, Correlation] = Field(default_factory=dict)
    macro_metric: Correlation | None = None
    maximum_absolute_error: float | None = Field(default=None, ge=0)

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))

    @model_validator(mode="after")
    def result_is_consistent(self):
        expected = {
            name: ref
            for name in ("selection_lock", "mapper", "predictions", "targets")
            if (ref := getattr(self.spec, name)) is not None
        }
        if not set(self.evidence_files) <= set(expected) or any(
            value != expected[name] for name, value in self.evidence_files.items()
        ):
            raise ValueError("decision evidence reference mismatch")
        archive_paths = {
            name: f"evidence/{name}.{'npz' if ref.format == 'npz' else 'json'}"
            for name, ref in self.evidence_files.items()
        }
        if any(
            name not in archive_paths or value != archive_paths[name]
            for name, value in self.evidence_archive.items()
        ):
            raise ValueError("invalid evaluated evidence archive")
        if (
            self.publication_status == "published"
            and self.disposition == "Ready"
            and self.evidence_archive != archive_paths
        ):
            raise ValueError(
                "published Ready requires its complete evaluated evidence archive"
            )
        if self.disposition == "Ready":
            if (
                self.reasons
                or set(self.evidence_files)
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
    for name in ("selection_lock", "mapper", "predictions", "targets"):
        ref = getattr(spec, name)
        if ref is not None and ref.format != (
            "npz" if name in {"predictions", "targets"} else "json"
        ):
            raise ValueError("incorrect evidence format: " + name)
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
        or spec.profile_reference is None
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


def _check_profile_reference(
    spec: StateReadoutPrecheckSpec, base: Path, payloads=None
) -> None:
    from alphacore.storage import read_bytes

    from alphadiana.benchmarks.bio.content import compare_contents

    if spec.profile == "custom":
        return
    if spec.profile_reference is None:
        raise ValueError(
            "registered profile requires an independently approved specification"
        )
    path = base / spec.profile_reference
    raw_approval = read_bytes(path.parent, path.name, limit=32 * 1024**2)
    approval_values = _json_values(raw_approval)
    approved = StateReadoutPrecheckSpec.model_validate_json(raw_approval)

    if not _provided_fields_match(
        approval_values, _json_values(approved.model_dump_json().encode())
    ):
        raise ValueError("approved profile JSON values lose type or numeric precision")
    if approved.profile_reference is not None:
        raise ValueError(
            "profile approval must be standalone, not a candidate or recursive reference"
        )
    excluded = {
        "profile_reference",
        "mapper",
        "selection_lock",
        "predictions",
        "targets",
    }
    if approved.model_dump(exclude=excluded) != spec.model_dump(exclude=excluded):
        raise ValueError(
            "registered profile differs from the independently approved specification"
        )
    if payloads is not None:
        for name in ("selection_lock", "mapper", "predictions", "targets"):
            ref, registered = getattr(spec, name), getattr(approved, name)
            if ref is None or registered is None or ref.format != registered.format:
                raise ValueError("registered profile has incomplete evidence: " + name)
            compare_contents(
                payloads[name], registered.read(path.parent), kind=ref.format
            )


def _measure(spec: StateReadoutPrecheckSpec, payloads: dict[str, bytes]):
    from io import BytesIO

    import numpy as np
    from scipy.stats import pearsonr, spearmanr

    from .target_scoring import score_arrays

    mapper = json.loads(payloads["mapper"])
    if not isinstance(mapper, dict):
        raise ValueError("mapper evidence must be a JSON object")  # noqa: TRY004 -- invalid evidence, not a Python caller type
    b = spec.binding
    expected_lock = {
        "schema_version": 2,
        "fit_ids": list(spec.fit_ids),
        "tune_ids": list(spec.tune_ids),
        "validation_ids": list(spec.validation_ids),
        "partition_seed": spec.partition_seed,
        "predictions_reference": spec.predictions.reference_path,
        "selection_locked_before_validation": True,
    }
    approved_lock = _json_values(json.dumps(expected_lock).encode())
    approved_lock["mapper"] = _json_values(payloads["mapper"])
    lock_values = _json_values(payloads["selection_lock"])
    if not isinstance(lock_values, dict):
        raise ValueError("selection lock evidence must be a JSON object")  # noqa: TRY004 -- malformed evidence
    if any(
        key not in lock_values or not _same_values(lock_values[key], value)
        for key, value in approved_lock.items()
    ):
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
        _check_profile_reference(spec, base)
        for name in ("selection_lock", "mapper", "predictions", "targets"):
            ref = getattr(spec, name)
            if ref is None:
                missing.append(name)
                continue
            try:
                payloads[name] = ref.read(base)
            except FileNotFoundError:
                missing.append(name)
                continue
            evidence[name] = ref
        if missing:
            disposition, reasons = (
                "Inconclusive",
                ("missing evidence: " + ", ".join(missing),),
            )
        else:
            _check_profile_reference(spec, base, payloads)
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
    except FileNotFoundError as exc:
        disposition, reasons = (
            "Inconclusive",
            ("missing approved evidence: " + str(exc),),
        )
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
        RecursionError,
        IndexError,
        BadZipFile,
        EOFError,
    ) as exc:
        disposition, reasons = "Not ready", (str(exc) or type(exc).__name__,)
    decision = StateReadoutPrecheckDecision(
        evaluation_id=uuid.uuid4().hex,
        spec=spec,
        disposition=disposition,
        reasons=reasons,
        evidence_files=evidence,
        correlations=correlations,
        macro_metric=macro,
        maximum_absolute_error=parity,
    )
    decision._evaluated_payloads.update(payloads)
    return decision


def load_precheck_decision(
    path: Path,
    *,
    expected_decision: dict,
    expected_spec: StateReadoutPrecheckSpec,
    expected_binding: StateReadoutBinding,
    evidence_base: Path,
    archive_base: Path | None = None,
    expected_mapper_values: dict | None = None,
) -> StateReadoutPrecheckDecision:
    """Read-only content admission, without recomputing held-out metrics."""
    from alphacore.storage import read_bytes

    from alphadiana.benchmarks.bio.content import compare_file_contents

    payload = read_bytes(path.parent, path.name, limit=32 * 1024**2)
    require_json_content(payload, expected_decision)
    decision = StateReadoutPrecheckDecision.model_validate_json(payload)
    if decision.spec != expected_spec or decision.spec.binding != expected_binding:
        raise ValueError("saved precheck decision binding mismatch")
    if decision.disposition != "Ready":
        raise ValueError("saved precheck decision is " + decision.disposition)
    if decision.publication_status != "published":
        raise ValueError(
            "saved precheck decision must be published with evaluated evidence"
        )
    archive_base = archive_base if archive_base is not None else path.parent
    payloads = {}
    for name in ("selection_lock", "mapper", "predictions", "targets"):
        ref = getattr(expected_spec, name)
        if ref is None:
            raise ValueError("saved precheck decision has missing evidence")
        payloads[name] = ref.read(evidence_base)
        archive = archive_base / decision.evidence_archive[name]
        if archive.samefile(evidence_base / ref.path) or archive.samefile(
            evidence_base / ref.reference_path
        ):
            raise ValueError(
                "evaluated evidence archive must be independent of mutable inputs"
            )
        try:
            compare_file_contents(payloads[name], archive, kind=ref.format)
        except ValueError as exc:
            raise ValueError("evaluated evidence changed: " + name) from exc
    if expected_mapper_values is not None:
        from alphadiana.benchmarks.bio.content import same_runtime_json_values

        if not same_runtime_json_values(
            json.loads(payloads["mapper"]), expected_mapper_values
        ):
            raise ValueError(
                "runtime mapper JSON content differs from evaluated evidence"
            )
    _check_profile_reference(expected_spec, evidence_base, payloads)
    return decision


def save_precheck_run(
    decision: StateReadoutPrecheckDecision, directory: Path
) -> StateReadoutPrecheckDecision:
    """Publish the exact evaluated payloads once, with decision.json last."""
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    if decision.disposition == "Ready" and set(decision._evaluated_payloads) != set(
        decision.evidence_files
    ):
        raise ValueError(
            "Ready publication requires the original evaluated evidence bytes"
        )
    archive = {}
    if decision._evaluated_payloads:
        (directory / "evidence").mkdir(mode=0o700)
    for name, payload in decision._evaluated_payloads.items():
        ref = decision.evidence_files[name]
        relative = f"evidence/{name}.{'npz' if ref.format == 'npz' else 'json'}"
        path = directory / relative
        with path.open("xb") as stream:
            stream.write(payload)
        path.chmod(0o400)
        from alphadiana.benchmarks.bio.content import verify_written_bytes

        verify_written_bytes(payload, path)
        archive[name] = relative
    data = decision.model_dump(mode="json")
    data.update(publication_status="published", evidence_archive=archive)
    published = StateReadoutPrecheckDecision.model_validate_json(
        json.dumps(data, allow_nan=False)
    )
    values = {
        "config.json": published.spec.model_dump(mode="json"),
        "metrics.json": {
            "correlations": published.correlations,
            "macro_metric": published.macro_metric,
            "maximum_absolute_error": published.maximum_absolute_error,
        },
        "run.json": {
            "schema_version": 2,
            "evaluation_id": published.evaluation_id,
            "disposition": published.disposition,
            "evidence_archive": archive,
        },
        "decision.reference.json": published.model_dump(mode="json"),
        "decision.json": published.model_dump(mode="json"),
    }
    for name, value in values.items():
        destination = directory / name
        temporary = destination.with_suffix(".tmp")
        temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
        temporary.chmod(
            0o400 if name in {"config.json", "decision.reference.json"} else 0o600
        )
        temporary.replace(destination)
    decision._evaluated_payloads.clear()
    return published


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
        from alphacore.storage import read_bytes

        raw_spec = read_bytes(args.spec.parent, args.spec.name, limit=32 * 1024**2)
        _json_values(raw_spec)
        spec = StateReadoutPrecheckSpec.model_validate_json(raw_spec)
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
    decision = save_precheck_run(decision, args.out)
    print(
        json.dumps(
            {"disposition": decision.disposition, "decision_digest": decision.digest}
        )
    )
    return 0 if decision.disposition == "Ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
