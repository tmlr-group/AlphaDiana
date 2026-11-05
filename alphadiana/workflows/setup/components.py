"""Explicit deferred built-in composition over capability-owned registries."""

from alphadiana.benchmarks.registry import BenchmarkRegistry as BenchmarkRegistry
from alphadiana.benchmarks.registry import register_benchmark as register_benchmark
from alphadiana.harness.registry import AgentRegistry as AgentRegistry
from alphadiana.harness.registry import register_agent as register_agent
from alphadiana.engine.sandbox.registry import SandboxRegistry as SandboxRegistry
from alphadiana.engine.sandbox.registry import register_sandbox as register_sandbox
from alphadiana.scorer.registry import ScorerRegistry as ScorerRegistry
from alphadiana.scorer.registry import register_scorer as register_scorer
from alphadiana.measurement.registry import MetricRegistry as MetricRegistry
from alphadiana.measurement.registry import register_metric as register_metric

from alphadiana._registry import _Registry as _Registry


def load_builtin_benchmarks() -> None:
    import alphadiana.benchmarks.ale_bench  # noqa: F401
    import alphadiana.benchmarks.evox_problems  # noqa: F401
    import alphadiana.benchmarks.hle_verified  # noqa: F401
    import alphadiana.benchmarks.prepared  # noqa: F401
    import alphadiana.benchmarks.math_optimization.benchmark  # noqa: F401
    import alphadiana.benchmarks.aime.benchmark  # noqa: F401
    import alphadiana.benchmarks.custom.benchmark  # noqa: F401
    import alphadiana.benchmarks.evox.benchmark  # noqa: F401
    import alphadiana.benchmarks.gpqa.benchmark  # noqa: F401
    import alphadiana.benchmarks.hle.benchmark  # noqa: F401
    import alphadiana.benchmarks.imo.benchmark  # noqa: F401
    import alphadiana.benchmarks.mmmu_pro.benchmark  # noqa: F401
    import alphadiana.benchmarks.robotics.benchmark  # noqa: F401
    import alphadiana.benchmarks.swe_bench.benchmark  # noqa: F401
    import alphadiana.benchmarks.terminal_bench2.benchmark  # noqa: F401


def load_builtin_agents() -> None:
    import alphadiana.integrations.apollo.adapter  # noqa: F401
    import alphadiana.harness.sweagent  # noqa: F401
    import alphadiana.harness.terminus2.agent  # noqa: F401
    import alphadiana.harness.container_patch.agent  # noqa: F401
    import alphadiana.harness.direct_llm.terminal  # noqa: F401
    import alphadiana.harness.openclaw.terminal  # noqa: F401
    import alphadiana.harness.opencode.terminal  # noqa: F401
    import alphadiana.harness.pi.harbor  # noqa: F401
    import alphadiana.harness.zeroclaw.terminal  # noqa: F401
    import alphadiana.harness.direct_llm.agent  # noqa: F401
    import alphadiana.harness.direct_vla.agent  # noqa: F401
    import alphadiana.harness.pi.agent  # noqa: F401
    import alphadiana.harness.deepseek_harness.agent  # noqa: F401
    import alphadiana.harness.openclaw.agent  # noqa: F401
    import alphadiana.harness.opencode.agent  # noqa: F401
    import alphadiana.harness.zeroclaw.agent  # noqa: F401


def load_builtin_agent_validators() -> None:
    """Load only adapters that expose config hooks without optional runtimes."""
    import alphadiana.harness.pi.harbor  # noqa: F401
    import alphadiana.integrations.apollo.adapter  # noqa: F401
    import alphadiana.harness.direct_vla.agent  # noqa: F401


def load_builtin_sandboxes() -> None:
    import alphadiana.engine.sandbox.local  # noqa: F401
    import alphadiana.engine.sandbox.podman  # noqa: F401
    import alphadiana.engine.sandbox.rock  # noqa: F401
    import alphadiana.engine.sandbox.swebench_container  # noqa: F401


def load_builtin_scorers() -> None:
    import alphadiana.benchmarks.ale_bench  # noqa: F401
    import alphadiana.benchmarks.evox_problems  # noqa: F401
    import alphadiana.benchmarks.hle_verified  # noqa: F401
    import alphadiana.scorer.prepared  # noqa: F401
    import alphadiana.benchmarks.math_optimization.scorer  # noqa: F401
    import alphadiana.benchmarks.imo.verify  # noqa: F401
    import alphadiana.benchmarks.evox.scorer  # noqa: F401
    import alphadiana.benchmarks.swe_bench.scorer  # noqa: F401
    import alphadiana.benchmarks.terminal_bench2.scorer  # noqa: F401
    import alphadiana.scorer.exact_match  # noqa: F401
    import alphadiana.scorer.llm_judge  # noqa: F401
    import alphadiana.scorer.math_verify_scorer  # noqa: F401
    import alphadiana.scorer.native_episode  # noqa: F401
    import alphadiana.scorer.numeric  # noqa: F401
    import alphadiana.scorer.integer  # noqa: F401


def load_builtin_metrics() -> None:
    import alphadiana.measurement.observations  # noqa: F401


def register_builtin_components() -> None:
    """Load every built-in registry family used by ``Runner``."""
    load_builtin_benchmarks()
    load_builtin_agents()
    load_builtin_sandboxes()
    load_builtin_scorers()
    load_builtin_metrics()
