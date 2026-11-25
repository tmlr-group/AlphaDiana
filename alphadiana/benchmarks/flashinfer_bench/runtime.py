"""Narrow bridge to the pinned official evaluator (no local scoring surrogate)."""

from __future__ import annotations

import json
import logging
import time
from importlib.metadata import distribution
from pathlib import Path

from alphadiana.data_preprocess.flashinfer import FLASHINFER_REVISION

logger = logging.getLogger(__name__)


class OfficialRuntime:
    def __init__(self, target_gpu: str):
        installed = distribution("flashinfer-bench")
        origin = json.loads(installed.read_text("direct_url.json") or "{}")
        if origin.get("vcs_info", {}).get("commit_id") != FLASHINFER_REVISION:
            raise RuntimeError(
                "Install the flashinfer-bench extra at Diana's pinned VCS revision"
            )
        import torch
        from flashinfer_bench.bench import BenchmarkConfig
        from flashinfer_bench.data import Definition, Solution, Trace, TraceSet

        from .isolated_runner import MemoryManagedBenchmark

        if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
            raise RuntimeError(
                "FlashInfer requires exactly one operator-selected visible CUDA GPU"
            )
        if torch.cuda.get_device_name(0) != target_gpu:
            raise RuntimeError(
                "Visible GPU differs from the pre-generation eligibility target"
            )
        self.Benchmark = MemoryManagedBenchmark
        self.Definition, self.Solution = Definition, Solution
        self.Trace, self.TraceSet = Trace, TraceSet
        # Preserve bundled tolerances, op-specific policy, trials and timing.
        self.config = BenchmarkConfig.default(use_isolated_runner=True)
        self.environment = {
            "flashinfer_bench": installed.version,
            "torch": torch.__version__,
            "cuda": torch.version.cuda,
            "gpu": torch.cuda.get_device_name(0),
            "capability": list(torch.cuda.get_device_capability(0)),
            "allocator_policy": "release_unused_at_isolated_worker_boundaries_v1",
        }

    def validate(self, definition: dict, workloads: list[dict]) -> None:
        self.Definition.model_validate(definition)
        for trace in workloads:
            self.Trace.model_validate(trace)

    def evaluate(
        self, definition: dict, workloads: list[dict], solution: dict, dataset_root: str
    ) -> dict:
        name = definition["name"]
        typed_definition = self.Definition.model_validate(definition)
        trace_set = self.TraceSet(
            root=Path(dataset_root),
            definitions={name: typed_definition},
            workloads={name: [self.Trace.model_validate(t) for t in workloads]},
            solutions={name: [self.Solution.model_validate(solution)]},
        )
        evidence = {
            "traces": [],
            "environment": self.environment,
            "official_config": self.config.model_dump(mode="json"),
            "resolved_eval_config": self.config.resolve_eval_config(
                typed_definition
            ).model_dump(mode="json"),
            "compilation_time_sec": None,
        }
        started = time.monotonic()
        benchmark = self.Benchmark(trace_set, self.config)
        try:
            result = benchmark.run_all(dump_traces=False, resume=False)
            evidence["traces"] = [
                t.model_dump(mode="json") for t in result.traces.get(name, [])
            ]
        except BaseException:
            try:
                benchmark.close()
            except BaseException:
                logger.exception("FlashInfer cleanup failed after evaluation failure")
            raise
        else:
            benchmark.close()
        finally:
            evidence["evaluation_wall_time_sec"] = time.monotonic() - started
        return evidence
