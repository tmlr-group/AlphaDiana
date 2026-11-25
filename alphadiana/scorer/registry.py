"""Scorer registrations owned by this capability; no workflow imports."""

from __future__ import annotations
from typing import TYPE_CHECKING
from alphadiana._registry import _Registry

if TYPE_CHECKING:
    from alphadiana.scorer.base import Scorer


class ScorerRegistry(_Registry["Scorer"]):
    """Independent scorer namespace; replacement registration is supported."""

    _registry: dict[str, type[Scorer]] = {}
    _label = "Scorer"

    @classmethod
    def register(cls, name: str, scorer_cls: type[Scorer]) -> None:
        # Preserve the public keyword argument while sharing the mechanics.
        super().register(name, scorer_cls)

    @classmethod
    def _missing_message(cls, name: str) -> str:
        available = ", ".join(cls.list()) or "(none)"
        return f"Scorer '{name}' is not registered. Available: {available}"


def register_scorer(name: str):
    """Register a scorer implementation under its stable configuration key."""
    return ScorerRegistry.decorator(name)


def load_builtin_scorers() -> None:
    import alphadiana.benchmarks.flashinfer_bench
    import alphadiana.benchmarks.perturbhd.scorer  # noqa: F401
    import alphadiana.integrations.apollo.robotics  # noqa: F401
    import alphadiana.benchmarks.ale_bench  # noqa: F401
    import alphadiana.benchmarks.evox_problems  # noqa: F401
    import alphadiana.benchmarks.sky_harbor  # noqa: F401
    import alphadiana.benchmarks.frontier_cs  # noqa: F401
    import alphadiana.benchmarks.hle_verified  # noqa: F401
    import alphadiana.scorer.prepared  # noqa: F401
    import alphadiana.benchmarks.math_optimization.scorer  # noqa: F401
    import alphadiana.benchmarks.imo.verify  # noqa: F401
    import alphadiana.benchmarks.evox.scorer  # noqa: F401
    import alphadiana.benchmarks.swe_bench.scorer  # noqa: F401
    import alphadiana.benchmarks.terminal_bench2.scorer  # noqa: F401
    import alphadiana.benchmarks.skysynth_kvstore.scorer  # noqa: F401
    import alphadiana.scorer.exact_match  # noqa: F401
    import alphadiana.scorer.llm_judge  # noqa: F401
    import alphadiana.scorer.math_verify_scorer  # noqa: F401
    import alphadiana.scorer.native_episode  # noqa: F401
    import alphadiana.scorer.numeric  # noqa: F401
    import alphadiana.scorer.integer  # noqa: F401
    import alphadiana.benchmarks.gears_perturb.scorer  # noqa: F401
