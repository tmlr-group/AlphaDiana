"""Allocator lifecycle adapter for Diana's pinned FlashInfer-Bench runner.

Keep upstream reference/candidate execution and timing unchanged. The parent
must return unused reference allocations before a separate candidate process
needs the same device; that child cannot reclaim the parent's allocator cache.
This module is imported only after OfficialRuntime validates the optional pin.
"""

import gc

import torch
from flashinfer_bench.bench import Benchmark
from flashinfer_bench.bench.runner.isolated_runner import (
    IsolatedRunner,
    SubprocessWorker,
)


class _ReleasingWorker(SubprocessWorker):
    def _release_unused_memory(self):
        torch.cuda.synchronize(self._device)
        gc.collect()
        with torch.cuda.device(self._device):
            torch.cuda.empty_cache()

    def run_ref(self, *args, **kwargs):
        try:
            return super().run_ref(*args, **kwargs)
        except Exception:
            self._release_unused_memory()
            raise

    def run_solution(self, *args, **kwargs):
        # Reference profiling is finished; live baselines remain available for
        # CUDA IPC. Cleanup is outside both reference and candidate timing.
        self._release_unused_memory()
        return super().run_solution(*args, **kwargs)

    def release(self, baseline):
        try:
            return super().release(baseline)
        finally:
            self._release_unused_memory()

    def close(self):
        try:
            return super().close()
        finally:
            self._release_unused_memory()


class _ReleasingRunner(IsolatedRunner):
    def __init__(self):
        super().__init__()
        # At this pinned revision newly constructed workers own no baselines or
        # processes. Keep the upstream scheduler and its retry behavior intact.
        self._workers = [self._relaunch_worker(w._device) for w in self._workers]

    def _relaunch_worker(self, device):
        return _ReleasingWorker(device)


class MemoryManagedBenchmark(Benchmark):
    def __init__(self, trace_set, config):
        if not config.use_isolated_runner:
            raise ValueError("Diana's memory adapter requires the isolated runner")
        super().__init__(trace_set, config)
        self._runner.close()
        self._runner = _ReleasingRunner()
