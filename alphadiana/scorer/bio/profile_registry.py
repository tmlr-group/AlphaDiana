"""MetricRegistry registrations for Bio expression-profile prediction metrics."""

from __future__ import annotations

import math
from collections.abc import Mapping

from alphadiana.measurement.observations import EvaluationMetric, MetricResult
from alphadiana.measurement.registry import register_metric

# Keep registration free of optional NumPy/SciPy Bio dependencies so global
# Runner setup succeeds in base installations.
_SUPPORTED_BASELINES = frozenset({"cell_mean", "train_mean"})


def _extract_aggregate_dict(score: object) -> Mapping[str, object]:
    for attr in ("predicted", "metadata"):
        candidate = getattr(score, attr, None)
        if isinstance(candidate, Mapping) and (
            "p_delta_top20" in candidate or "pds" in candidate or "mae" in candidate
        ):
            return candidate
    metadata = getattr(score, "metadata", None)
    if isinstance(metadata, Mapping):
        agg = metadata.get("aggregate")
        if isinstance(agg, Mapping):
            return agg
    raise ValueError("score does not contain expression-profile aggregate metrics")


def _extract_finite_float(mapping: Mapping[str, object], key: str) -> float:
    if key not in mapping:
        raise ValueError(f"missing aggregate metric {key!r}")
    value = mapping[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"aggregate metric {key!r} must be numeric")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"aggregate metric {key!r} must be finite")
    return parsed


@register_metric("profile_delta_pearson")
class ProfileDeltaPearsonMetric(EvaluationMetric):
    """Aggregate top-k DE delta Pearson correlation (p_delta_top20)."""

    @property
    def name(self) -> str:
        return "profile_delta_pearson"

    def measure(self, task, response, score) -> MetricResult:
        agg = _extract_aggregate_dict(score)
        return MetricResult(
            value=_extract_finite_float(agg, "p_delta_top20"),
            unit="pearson_r",
            metadata={"higher_is_better": True, "aggregation": "macro_perturbation"},
        )


@register_metric("profile_all_gene_pearson")
class ProfileAllGenePearsonMetric(EvaluationMetric):
    """Contrast-only all-gene Pearson correlation (misleading as standalone score)."""

    @property
    def name(self) -> str:
        return "profile_all_gene_pearson"

    def measure(self, task, response, score) -> MetricResult:
        agg = _extract_aggregate_dict(score)
        return MetricResult(
            value=_extract_finite_float(agg, "all_gene_pearson"),
            unit="pearson_r",
            metadata={
                "higher_is_better": True,
                "contrast_only": True,
                "warning": (
                    "Misleading standalone metric: cell_mean scores near 1.0 due to "
                    "baseline gene expression variance."
                ),
            },
        )


@register_metric("profile_mae")
class ProfileMAEMetric(EvaluationMetric):
    """Aggregate all-gene mean absolute error."""

    @property
    def name(self) -> str:
        return "profile_mae"

    def measure(self, task, response, score) -> MetricResult:
        agg = _extract_aggregate_dict(score)
        return MetricResult(
            value=_extract_finite_float(agg, "mae"),
            unit="expression_l1_mean",
            metadata={"higher_is_better": False, "aggregation": "macro_perturbation"},
        )


@register_metric("profile_pds")
class ProfilePDSMetric(EvaluationMetric):
    """Aggregate Perturbation Discrimination Score (L1 retrieval rank in [0, 1])."""

    @property
    def name(self) -> str:
        return "profile_pds"

    def measure(self, task, response, score) -> MetricResult:
        agg = _extract_aggregate_dict(score)
        return MetricResult(
            value=_extract_finite_float(agg, "pds"),
            unit="normalized_rank",
            metadata={"higher_is_better": True, "chance": 0.5},
        )


@register_metric("profile_des")
class ProfileDESMetric(EvaluationMetric):
    """Aggregate Differential Expression Score (deferred for mean-only tracks)."""

    @property
    def name(self) -> str:
        return "profile_des"

    def measure(self, task, response, score) -> MetricResult:
        agg = _extract_aggregate_dict(score)
        des_status = agg.get("des_status", "deferred")
        if des_status == "deferred":
            if agg.get("des") is not None:
                raise ValueError("aggregate metric 'des' must be None when des_status='deferred'")
            return MetricResult(
                value=None,
                unit="f1",
                metadata={"status": "deferred", "higher_is_better": True},
            )
        if des_status != "enabled":
            raise ValueError(f"invalid aggregate des_status: {des_status!r}")
        if agg.get("des") is None:
            raise ValueError("aggregate metric 'des' is missing while des_status='enabled'")
        value = _extract_finite_float(agg, "des")
        if not 0.0 <= value <= 1.0:
            raise ValueError("aggregate metric 'des' must be in [0, 1]")
        return MetricResult(
            value=value,
            unit="f1",
            metadata={"status": "enabled", "higher_is_better": True},
        )


@register_metric("profile_delta_mean")
class ProfileDeltaMeanMetric(EvaluationMetric):
    """Percent improvement over a configured baseline (cell_mean or train_mean)."""

    def __init__(self) -> None:
        self._baseline = "train_mean"
        self._metric_key = "p_delta_top20"

    @property
    def name(self) -> str:
        return "profile_delta_mean"

    def setup(self, config: dict) -> None:
        if not isinstance(config, Mapping):
            raise TypeError("profile_delta_mean config must be a mapping")
        unknown = set(config) - {"baseline", "metric"}
        if unknown:
            raise ValueError(f"profile_delta_mean config has unknown keys: {sorted(unknown)}")
        raw_baseline = config.get("baseline", "train_mean")
        if not isinstance(raw_baseline, str) or not raw_baseline.strip():
            raise ValueError("profile_delta_mean baseline must be a non-empty string")
        baseline = raw_baseline.strip()
        if baseline not in _SUPPORTED_BASELINES:
            raise ValueError(
                f"profile_delta_mean baseline must be in {sorted(_SUPPORTED_BASELINES)}; "
                f"got {baseline!r}"
            )
        raw_metric = config.get("metric", "p_delta_top20")
        if not isinstance(raw_metric, str) or not raw_metric.strip():
            raise ValueError("profile_delta_mean metric must be a non-empty string")
        metric_key = raw_metric.strip()
        allowed_metrics = {"p_delta_top20", "all_gene_pearson", "mae", "pds", "des"}
        if metric_key not in allowed_metrics:
            raise ValueError(
                f"profile_delta_mean metric must be in {sorted(allowed_metrics)}; "
                f"got {metric_key!r}"
            )
        self._baseline = baseline
        self._metric_key = metric_key

    def measure(self, task, response, score) -> MetricResult:
        metadata = getattr(score, "metadata", None)
        if not isinstance(metadata, Mapping):
            raise TypeError("score metadata must be a mapping")
        improvements = metadata.get("improvements_over_baselines")
        if not isinstance(improvements, Mapping) or self._baseline not in improvements:
            raise ValueError(
                f"score metadata missing improvements_over_baselines[{self._baseline!r}]"
            )
        baseline_map = improvements[self._baseline]
        if not isinstance(baseline_map, Mapping) or self._metric_key not in baseline_map:
            raise ValueError(
                f"improvements_over_baselines[{self._baseline!r}] missing {self._metric_key!r}"
            )
        raw_val = baseline_map[self._metric_key]
        if raw_val is None:
            return MetricResult(
                value=None,
                unit="percent",
                metadata={
                    "baseline": self._baseline,
                    "metric": self._metric_key,
                    "undefined_reason": "zero_or_deferred_baseline",
                },
            )
        return MetricResult(
            value=_extract_finite_float(baseline_map, self._metric_key),
            unit="percent",
            metadata={"baseline": self._baseline, "metric": self._metric_key},
        )


__all__ = [
    "ProfileAllGenePearsonMetric",
    "ProfileDESMetric",
    "ProfileDeltaMeanMetric",
    "ProfileDeltaPearsonMetric",
    "ProfileMAEMetric",
    "ProfilePDSMetric",
]
