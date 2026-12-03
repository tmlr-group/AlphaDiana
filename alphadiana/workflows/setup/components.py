"""Explicit deferred built-in composition over capability-owned registries."""

from alphadiana.benchmarks.registry import BenchmarkRegistry as BenchmarkRegistry
from alphadiana.benchmarks.registry import register_benchmark as register_benchmark
from alphadiana.harness.registry import AgentRegistry as AgentRegistry
from alphadiana.harness.registry import register_agent as register_agent
from alphadiana.harness.sandboxes.registry import SandboxRegistry as SandboxRegistry
from alphadiana.harness.sandboxes.registry import register_sandbox as register_sandbox
from alphadiana.scorer.registry import ScorerRegistry as ScorerRegistry
from alphadiana.scorer.registry import register_scorer as register_scorer
from alphadiana.scorer.registry import load_builtin_scorers
from alphadiana.measurement.registry import MetricRegistry as MetricRegistry
from alphadiana.measurement.registry import register_metric as register_metric

from alphadiana._extensions import load_extension_components
from alphadiana._registry import _Registry as _Registry


def load_builtin_benchmarks() -> None:
    import alphadiana.benchmarks.flashinfer_bench
    import alphadiana.benchmarks.ale.ale_bench  # noqa: F401
    import alphadiana.benchmarks.skydiscover.problems  # noqa: F401
    import alphadiana.benchmarks.harbor_single_file  # noqa: F401
    import alphadiana.benchmarks.skydiscover.frontier_cs  # noqa: F401
    import alphadiana.benchmarks.hle.verified  # noqa: F401
    import alphadiana.benchmarks.prepared  # noqa: F401
    import alphadiana.benchmarks.review_cases
    import alphadiana.benchmarks.math_optimization.benchmark  # noqa: F401
    import alphadiana.benchmarks.aime.benchmark  # noqa: F401
    import alphadiana.benchmarks.custom.benchmark  # noqa: F401
    import alphadiana.benchmarks.skysynth_kvstore.benchmark  # noqa: F401
    import alphadiana.benchmarks.skydiscover.benchmark  # noqa: F401
    import alphadiana.benchmarks.gpqa.benchmark  # noqa: F401
    import alphadiana.benchmarks.hle.benchmark  # noqa: F401
    import alphadiana.benchmarks.imo.benchmark  # noqa: F401
    import alphadiana.benchmarks.mmmu_pro.benchmark  # noqa: F401
    import alphadiana.benchmarks.swe_bench.benchmark  # noqa: F401
    import alphadiana.benchmarks.terminal_bench2.benchmark  # noqa: F401

    load_extension_components("benchmark")


def load_builtin_agents() -> None:
    import alphadiana.harness.studio.agent
    import alphadiana.harness.apollo.agent  # noqa: F401
    import alphadiana.harness.sweagent.agent  # noqa: F401
    import alphadiana.harness.mini_swe_agent.agent  # noqa: F401
    import alphadiana.harness.terminus2.agent  # noqa: F401
    import alphadiana.harness.terminus2.native  # noqa: F401
    import alphadiana.harness.swebench_docker.agent  # noqa: F401
    import alphadiana.harness.direct_llm.terminal  # noqa: F401
    import alphadiana.harness.openclaw.terminal  # noqa: F401
    import alphadiana.harness.opencode.terminal  # noqa: F401
    import alphadiana.harness.pi.harbor  # noqa: F401
    import alphadiana.harness.zeroclaw.terminal  # noqa: F401
    import alphadiana.harness.direct_llm.agent  # noqa: F401
    import alphadiana.harness.pi.agent  # noqa: F401
    import alphadiana.harness.deepseek_harness.agent  # noqa: F401
    import alphadiana.harness.openclaw.agent  # noqa: F401
    import alphadiana.harness.opencode.agent  # noqa: F401
    import alphadiana.harness.zeroclaw.agent  # noqa: F401

    load_extension_components("agent")


def load_builtin_agent_validators() -> None:
    """Load only adapters that expose config hooks without optional runtimes."""
    import alphadiana.harness.studio.agent
    import alphadiana.harness.pi.harbor  # noqa: F401
    import alphadiana.harness.apollo.agent  # noqa: F401
    import alphadiana.harness.opencode.agent  # noqa: F401

    load_extension_components("agent")


def load_builtin_sandboxes() -> None:
    import alphadiana.harness.sandboxes.local  # noqa: F401
    import alphadiana.harness.sandboxes.podman  # noqa: F401
    import alphadiana.harness.sandboxes.rock  # noqa: F401
    import alphadiana.harness.sandboxes.swebench_container  # noqa: F401


def load_builtin_metrics() -> None:
    import alphadiana.measurement.observations  # noqa: F401

    load_extension_components("metric")


def register_builtin_components() -> None:
    """Load every built-in registry family used by ``Runner``."""
    load_builtin_benchmarks()
    load_builtin_agents()
    load_builtin_sandboxes()
    load_builtin_scorers()
    load_builtin_metrics()
