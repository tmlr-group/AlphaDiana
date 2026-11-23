"""Leak-resistant transport, budget, and test-once bundle for profile grading."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .ledger import TestOnceLedger, ValidationBudget
from .profile_entrypoint import (
    MAX_PROFILE_BATCH_VALUES,
    MAX_PROFILE_SUBMISSIONS_PER_REQUEST,
)
from .profile_metrics import ProfileAggregateMetrics
from .profile_models import ProfileSubmission, normalize_sha256_digest
from .sandbox import AggregateRunner, EvaluationSandboxError

_AGGREGATE_FIELDS = frozenset(
    {"p_delta_top20", "all_gene_pearson", "mae", "pds", "des", "des_status"}
)
_IMPROVEMENT_FIELDS = frozenset({"p_delta_top20", "all_gene_pearson", "mae", "pds", "des"})
_BASELINE_NAMES = frozenset({"cell_mean", "train_mean"})


@dataclass(frozen=True)
class ProfileEvaluationResponse:
    """Strictly aggregate evaluation output including baselines and Δmean."""

    aggregates: Mapping[str, ProfileAggregateMetrics]
    baselines: Mapping[str, ProfileAggregateMetrics]
    improvements_over_baselines: Mapping[str, Mapping[str, Mapping[str, float | None]]]


@dataclass(frozen=True)
class FinalProfileEvaluationResult:
    """Final test-once evaluation outcome for expression-profile prediction."""

    initial: ProfileAggregateMetrics
    final: ProfileAggregateMetrics
    controls: Mapping[str, ProfileAggregateMetrics]
    baselines: Mapping[str, ProfileAggregateMetrics]
    improvements_over_baselines: Mapping[str, Mapping[str, Mapping[str, float | None]]]
    receipt: str


@dataclass(frozen=True, slots=True)
class _PreparedProfileRequest:
    payload: bytes
    request: Mapping[str, object] | None
    expected_names: frozenset[str]


def run_profile_aggregate(
    runner: AggregateRunner,
    submissions: Mapping[str, ProfileSubmission],
) -> ProfileEvaluationResponse:
    """Submit a profile batch and accept only the strict aggregate response schema."""
    prepared = _preflight_request(runner, submissions)
    return _execute_profile_request(runner, prepared)


def _preflight_request(
    runner: AggregateRunner,
    submissions: Mapping[str, ProfileSubmission],
) -> _PreparedProfileRequest:
    """Validate serialized request validity and byte limit before claiming budgets."""
    if not submissions or any(not _safe_name(name) for name in submissions):
        raise ValueError("submission names must be non-empty safe identifiers")
    if len(submissions) > MAX_PROFILE_SUBMISSIONS_PER_REQUEST:
        raise ValueError(
            f"profile request exceeds maximum batch size ({MAX_PROFILE_SUBMISSIONS_PER_REQUEST})"
        )
    if any(not isinstance(sub, ProfileSubmission) for sub in submissions.values()):
        raise TypeError("submissions values must be ProfileSubmission instances")
    total_values = sum(len(sub.perturbation_ids) * sub.n_genes for sub in submissions.values())
    if total_values > MAX_PROFILE_BATCH_VALUES:
        raise EvaluationSandboxError(
            f"evaluator request exceeds decoded batch value limit ({MAX_PROFILE_BATCH_VALUES})"
        )
    request: dict[str, object] = {
        "schema_version": 1,
        "submissions": {name: sub.to_wire() for name, sub in submissions.items()},
    }
    try:
        payload = json.dumps(request, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        raise EvaluationSandboxError("evaluator request is not valid JSON") from None
    max_input_bytes = getattr(runner, "max_input_bytes", None)
    if (
        not isinstance(max_input_bytes, bool)
        and isinstance(max_input_bytes, int)
        and max_input_bytes > 0
        and len(payload) > max_input_bytes
    ):
        raise EvaluationSandboxError("evaluator request exceeds size limit")
    uses_byte_transport = callable(getattr(runner, "run_bytes", None))
    return _PreparedProfileRequest(
        payload=payload,
        request=None if uses_byte_transport else request,
        expected_names=frozenset(submissions),
    )


def _execute_profile_request(
    runner: AggregateRunner,
    prepared: _PreparedProfileRequest,
) -> ProfileEvaluationResponse:
    expected_names = prepared.expected_names
    run_bytes = getattr(runner, "run_bytes", None)
    try:
        if callable(run_bytes):
            raw = run_bytes(prepared.payload)
        else:
            assert prepared.request is not None
            raw = runner(prepared.request)
    except EvaluationSandboxError:
        raise
    except Exception:  # noqa: BLE001 - redact injected runner errors
        raise EvaluationSandboxError("protected evaluator failed") from None

    expected_top = {"schema_version", "aggregates", "baselines", "improvements_over_baselines"}
    if not isinstance(raw, Mapping) or set(raw) != expected_top or raw["schema_version"] != 1:
        raise EvaluationSandboxError("protected evaluator returned an unexpected schema")

    raw_aggregates = raw["aggregates"]
    if not isinstance(raw_aggregates, dict) or set(raw_aggregates) != expected_names:
        raise EvaluationSandboxError("protected evaluator returned an unexpected aggregate set")
    aggregates = {
        name: _parse_aggregate(value) for name, value in raw_aggregates.items()
    }

    raw_baselines = raw["baselines"]
    if not isinstance(raw_baselines, dict) or set(raw_baselines) != _BASELINE_NAMES:
        raise EvaluationSandboxError("protected evaluator returned an unexpected baseline set")
    baselines = {
        name: _parse_aggregate(value) for name, value in raw_baselines.items()
    }

    raw_improvements = raw["improvements_over_baselines"]
    if not isinstance(raw_improvements, dict) or set(raw_improvements) != expected_names:
        raise EvaluationSandboxError("protected evaluator returned unexpected improvements")
    improvements: dict[str, Mapping[str, Mapping[str, float | None]]] = {}
    for name, per_baseline in raw_improvements.items():
        if not isinstance(per_baseline, dict) or set(per_baseline) != _BASELINE_NAMES:
            raise EvaluationSandboxError("protected evaluator returned non-aggregate fields")
        parsed_baselines: dict[str, Mapping[str, float | None]] = {}
        for baseline_name, metric_map in per_baseline.items():
            if not isinstance(metric_map, dict) or set(metric_map) != _IMPROVEMENT_FIELDS:
                raise EvaluationSandboxError("protected evaluator returned non-aggregate fields")
            parsed_baselines[baseline_name] = MappingProxyType(
                {k: _optional_finite(v) for k, v in metric_map.items()}
            )
        improvements[name] = MappingProxyType(parsed_baselines)

    return ProfileEvaluationResponse(
        aggregates=MappingProxyType(aggregates),
        baselines=MappingProxyType(baselines),
        improvements_over_baselines=MappingProxyType(improvements),
    )


def evaluate_profile_validation(
    runner: AggregateRunner,
    budget: ValidationBudget,
    submission: ProfileSubmission,
) -> ProfileEvaluationResponse:
    """Consume one validation claim before invoking the profile evaluator."""
    if not isinstance(submission, ProfileSubmission):
        raise TypeError("submission must be a ProfileSubmission")
    submissions = {"validation": submission}
    prepared = _preflight_request(runner, submissions)
    budget.claim()
    return _execute_profile_request(runner, prepared)


@dataclass(frozen=True)
class FinalProfileEvaluationBundle:
    """Evaluate initial, final, and controls behind one TestOnceLedger claim."""

    runner: AggregateRunner
    ledger: TestOnceLedger
    scope: str
    evaluation_index: tuple[str, ...]
    gene_axis_digest: str
    n_genes: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.scope, str) or not self.scope:
            raise ValueError("test scope must be a non-empty string")
        normalized = normalize_sha256_digest(self.gene_axis_digest, field_name="gene_axis_digest")
        object.__setattr__(self, "gene_axis_digest", normalized)
        object.__setattr__(self, "evaluation_index", tuple(self.evaluation_index))

    def evaluate(
        self,
        *,
        initial: ProfileSubmission | Mapping[str, Iterable[float]],
        final: ProfileSubmission | Mapping[str, Iterable[float]],
        controls: Mapping[str, ProfileSubmission | Mapping[str, Iterable[float]]] | None = None,
    ) -> FinalProfileEvaluationResult:
        submissions: dict[str, ProfileSubmission] = {
            "initial": self._validated(initial),
            "final": self._validated(final),
        }
        for name, sub in (controls or {}).items():
            if name in {"initial", "final"}:
                raise ValueError("control names initial and final are reserved")
            if not _safe_name(name):
                raise ValueError("control names must be non-empty safe identifiers")
            submissions[f"control_{name}"] = self._validated(sub)

        # Preflight request serialization and size cap before consuming the test;
        # once claimed, any runner execution crash or timeout consumes the test.
        prepared = _preflight_request(self.runner, submissions)
        receipt = self.ledger.claim(self.scope)
        response = _execute_profile_request(self.runner, prepared)
        control_results = {
            name.removeprefix("control_"): value
            for name, value in response.aggregates.items()
            if name.startswith("control_")
        }
        return FinalProfileEvaluationResult(
            initial=response.aggregates["initial"],
            final=response.aggregates["final"],
            controls=MappingProxyType(control_results),
            baselines=response.baselines,
            improvements_over_baselines=response.improvements_over_baselines,
            receipt=receipt,
        )

    def _validated(
        self, value: ProfileSubmission | Mapping[str, Iterable[float]]
    ) -> ProfileSubmission:
        if isinstance(value, ProfileSubmission):
            return ProfileSubmission.validate(
                value.profiles,
                self.evaluation_index,
                gene_axis_digest=value.gene_axis_digest,
                expected_gene_axis_digest=self.gene_axis_digest,
                expected_n_genes=self.n_genes,
            )
        return ProfileSubmission.validate(
            value,
            self.evaluation_index,
            gene_axis_digest=self.gene_axis_digest,
            expected_gene_axis_digest=self.gene_axis_digest,
            expected_n_genes=self.n_genes,
        )


def _parse_aggregate(value: object) -> ProfileAggregateMetrics:
    if not isinstance(value, dict) or set(value) != _AGGREGATE_FIELDS:
        raise EvaluationSandboxError("protected evaluator returned non-aggregate fields")
    des_status = value["des_status"]
    if des_status not in ("enabled", "deferred"):
        raise EvaluationSandboxError("protected evaluator returned invalid des_status")
    try:
        return ProfileAggregateMetrics(
            p_delta_top20=_finite(value["p_delta_top20"]),
            all_gene_pearson=_finite(value["all_gene_pearson"]),
            mae=_finite(value["mae"]),
            pds=_finite(value["pds"]),
            des=_optional_finite(value["des"]),
            des_status=des_status,
        )
    except (TypeError, ValueError):
        raise EvaluationSandboxError("protected evaluator returned invalid aggregate values") from None


def _finite(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EvaluationSandboxError("protected evaluator returned an invalid metric")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise EvaluationSandboxError("protected evaluator returned a non-finite metric")
    return parsed


def _optional_finite(value: object) -> float | None:
    if value is None:
        return None
    return _finite(value)


def _safe_name(value: str) -> bool:
    return isinstance(value, str) and bool(value) and all(c.isalnum() or c in "_-" for c in value)


__all__ = [
    "FinalProfileEvaluationBundle",
    "FinalProfileEvaluationResult",
    "ProfileEvaluationResponse",
    "evaluate_profile_validation",
    "run_profile_aggregate",
]
