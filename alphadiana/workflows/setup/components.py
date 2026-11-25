"""Explicit deferred built-in composition over capability-owned registries."""

from alphadiana.benchmarks.registry import BenchmarkRegistry as BenchmarkRegistry
from alphadiana.benchmarks.registry import register_benchmark as register_benchmark
from alphadiana.harness.registry import AgentRegistry as AgentRegistry
from alphadiana.harness.registry import register_agent as register_agent
from alphadiana.harness.environments.registry import SandboxRegistry as SandboxRegistry
from alphadiana.harness.environments.registry import register_sandbox as register_sandbox
from alphadiana.scorer.registry import ScorerRegistry as ScorerRegistry
from alphadiana.scorer.registry import register_scorer as register_scorer
from alphadiana.scorer.registry import load_builtin_scorers
from alphadiana.measurement.registry import MetricRegistry as MetricRegistry
from alphadiana.measurement.registry import register_metric as register_metric

from alphadiana._registry import _Registry as _Registry


def load_builtin_benchmarks() -> None:
    import alphadiana.benchmarks.flashinfer_bench
    import alphadiana.benchmarks.perturbhd.benchmark  # noqa: F401
    import alphadiana.benchmarks.ale_bench  # noqa: F401
    import alphadiana.benchmarks.evox_problems  # noqa: F401
    import alphadiana.benchmarks.sky_harbor  # noqa: F401
    import alphadiana.benchmarks.frontier_cs  # noqa: F401
    import alphadiana.benchmarks.hle_verified  # noqa: F401
    import alphadiana.benchmarks.prepared  # noqa: F401
    import alphadiana.benchmarks.review_cases
    import alphadiana.benchmarks.math_optimization.benchmark  # noqa: F401
    import alphadiana.benchmarks.aime.benchmark  # noqa: F401
    import alphadiana.benchmarks.custom.benchmark  # noqa: F401
    import alphadiana.benchmarks.skysynth_kvstore.benchmark  # noqa: F401
    import alphadiana.benchmarks.evox.benchmark  # noqa: F401
    import alphadiana.benchmarks.gpqa.benchmark  # noqa: F401
    import alphadiana.benchmarks.hle.benchmark  # noqa: F401
    import alphadiana.benchmarks.imo.benchmark  # noqa: F401
    import alphadiana.benchmarks.mmmu_pro.benchmark  # noqa: F401
    import alphadiana.benchmarks.robotics.benchmark  # noqa: F401
    import alphadiana.benchmarks.robotics.robodojo  # noqa: F401
    import alphadiana.benchmarks.swe_bench.benchmark  # noqa: F401
    import alphadiana.benchmarks.terminal_bench2.benchmark  # noqa: F401
    import alphadiana.benchmarks.gears_perturb.benchmark  # noqa: F401


def load_builtin_agents() -> None:
    import alphadiana.harness.studio
    import alphadiana.harness.direct_bio.agent  # noqa: F401
    import alphadiana.harness.gears.agent  # noqa: F401
    import alphadiana.integrations.apollo.adapter  # noqa: F401
    import alphadiana.integrations.apollo.robotics  # noqa: F401
    import alphadiana.integrations.apollo.robot_pi  # noqa: F401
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
    import alphadiana.harness.direct_bio.agent  # noqa: F401
    import alphadiana.harness.gears.agent  # noqa: F401
    import alphadiana.harness.studio
    """Load only adapters that expose config hooks without optional runtimes."""
    import alphadiana.harness.pi.harbor  # noqa: F401
    import alphadiana.integrations.apollo.adapter  # noqa: F401
    import alphadiana.integrations.apollo.robotics  # noqa: F401
    import alphadiana.integrations.apollo.robot_pi  # noqa: F401
    import alphadiana.harness.direct_vla.agent  # noqa: F401


def load_builtin_sandboxes() -> None:
    import alphadiana.harness.environments.local  # noqa: F401
    import alphadiana.harness.environments.podman  # noqa: F401
    import alphadiana.harness.environments.rock  # noqa: F401
    import alphadiana.harness.environments.swebench_container  # noqa: F401




def load_builtin_metrics() -> None:
    import alphadiana.measurement.observations  # noqa: F401
    import alphadiana.scorer.bio.profile_registry


def register_builtin_components() -> None:
    """Load every built-in registry family used by ``Runner``."""
    load_builtin_benchmarks()
    load_builtin_agents()
    load_builtin_sandboxes()
    load_builtin_scorers()
    load_builtin_metrics()
