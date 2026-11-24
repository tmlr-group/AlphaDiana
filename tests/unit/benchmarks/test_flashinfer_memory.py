"""CPU lifecycle contracts; these fixtures are not GPU performance evidence."""

import importlib.util
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def adapter(monkeypatch):
    state = SimpleNamespace(live=0, cached=0, events=[], result=object())

    def empty_cache():
        state.events.append("empty_cache")
        state.cached = 0

    cuda = SimpleNamespace(
        synchronize=lambda device: state.events.append(("synchronize", device)),
        device=lambda device: nullcontext(),
        empty_cache=empty_cache,
    )

    class Worker:
        def __init__(self, device):
            self._device = device

        def run_ref(self, fail=False):
            state.events.append("reference_and_timing")
            state.live, state.cached = 2, 36
            if fail:
                state.live = 0
                raise RuntimeError("reference failed")
            return "baseline"

        def run_solution(self, solution, baseline, config):
            # Simulate a child needing four units of a 40-unit device. The
            # child cannot reclaim its parent's 36 units of cached allocations.
            if state.live + state.cached + 4 > 40:
                raise RuntimeError("child OOM")
            assert state.live == 2
            state.events.append("candidate_and_timing")
            if solution == "raises":
                raise RuntimeError("candidate failed")
            return state.result

        def release(self, baseline):
            assert baseline == "baseline"
            state.live, state.cached = 0, state.cached + 2

        def close(self):
            state.live, state.cached = 0, state.cached + 2

    class Runner:
        def __init__(self):
            self._workers = [Worker("cuda:0")]

        def close(self):
            for worker in self._workers:
                worker.close()

    class Benchmark:
        def __init__(self, trace_set, config):
            self.trace_set, self.config = trace_set, config
            self._runner = Runner()

        def close(self):
            self._runner.close()

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    monkeypatch.setitem(
        sys.modules, "flashinfer_bench.bench", SimpleNamespace(Benchmark=Benchmark)
    )
    monkeypatch.setitem(
        sys.modules,
        "flashinfer_bench.bench.runner.isolated_runner",
        SimpleNamespace(IsolatedRunner=Runner, SubprocessWorker=Worker),
    )
    source = (
        Path(__file__).parents[3]
        / "alphadiana/benchmarks/flashinfer_bench/isolated_runner.py"
    )
    spec = importlib.util.spec_from_file_location("memory_adapter_under_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, state, Worker


def test_parent_releases_cache_before_child_without_releasing_baseline(adapter):
    module, state, original = adapter
    upstream = original("cuda:0")
    baseline = upstream.run_ref()
    with pytest.raises(RuntimeError, match="child OOM"):
        upstream.run_solution("candidate", baseline, None)

    worker = module._ReleasingWorker("cuda:0")
    state.events.clear()
    baseline = worker.run_ref()
    assert state.events == ["reference_and_timing"]
    assert worker.run_solution("candidate", baseline, None) is state.result
    assert state.events == [
        "reference_and_timing",
        ("synchronize", "cuda:0"),
        "empty_cache",
        "candidate_and_timing",
    ]
    worker.release(baseline)
    assert (state.live, state.cached) == (0, 0)
    # Creating the adapter did not patch other users of the upstream class.
    baseline = upstream.run_ref()
    with pytest.raises(RuntimeError, match="child OOM"):
        upstream.run_solution("candidate", baseline, None)


def test_reference_failure_cleans_cache_and_keeps_failure(adapter):
    module, state, _ = adapter
    worker = module._ReleasingWorker("cuda:0")
    with pytest.raises(RuntimeError, match="reference failed"):
        worker.run_ref(fail=True)
    assert (state.live, state.cached) == (0, 0)


def test_candidate_failure_keeps_failure_and_close_releases_baseline(adapter):
    module, state, _ = adapter
    worker = module._ReleasingWorker("cuda:0")
    baseline = worker.run_ref()
    with pytest.raises(RuntimeError, match="candidate failed"):
        worker.run_solution("raises", baseline, None)
    assert state.live == 2
    worker.close()
    assert (state.live, state.cached) == (0, 0)


def test_benchmark_owns_adapted_workers_including_replacements(adapter):
    module, state, _ = adapter
    trace_set, config = object(), SimpleNamespace(use_isolated_runner=True)
    benchmark = module.MemoryManagedBenchmark(trace_set, config)
    assert benchmark.trace_set is trace_set and benchmark.config is config
    runner = benchmark._runner
    assert isinstance(runner._workers[0], module._ReleasingWorker)
    assert isinstance(runner._relaunch_worker("cuda:0"), module._ReleasingWorker)
    runner._workers[0].run_ref()
    benchmark.close()
    assert (state.live, state.cached) == (0, 0)


def test_persistent_runner_is_not_silently_changed(adapter):
    module, _, _ = adapter
    with pytest.raises(ValueError, match="requires the isolated runner"):
        module.MemoryManagedBenchmark(None, SimpleNamespace(use_isolated_runner=False))


def test_official_runtime_selects_adapter_after_pin_validation(adapter, monkeypatch):
    from alphadiana.benchmarks.flashinfer_bench import runtime
    from alphadiana.data_preprocess.flashinfer import FLASHINFER_REVISION

    module, _, _ = adapter
    monkeypatch.setattr(
        runtime,
        "distribution",
        lambda _: SimpleNamespace(
            version="fixture",
            read_text=lambda _: (
                '{"vcs_info":{"commit_id":"' + FLASHINFER_REVISION + '"}}'
            ),
        ),
    )
    torch = sys.modules["torch"]
    torch.__version__, torch.version = "fixture", SimpleNamespace(cuda="fixture")
    torch.cuda.is_available = lambda: True
    torch.cuda.device_count = lambda: 1
    torch.cuda.get_device_name = lambda _: "fixture GPU"
    torch.cuda.get_device_capability = lambda _: (8, 0)
    config = SimpleNamespace(use_isolated_runner=True)
    sys.modules["flashinfer_bench.bench"].BenchmarkConfig = SimpleNamespace(
        default=lambda **kwargs: config
    )
    monkeypatch.setitem(
        sys.modules,
        "flashinfer_bench.data",
        SimpleNamespace(
            Definition=object, Solution=object, Trace=object, TraceSet=object
        ),
    )
    monkeypatch.setitem(
        sys.modules, "alphadiana.benchmarks.flashinfer_bench.isolated_runner", module
    )
    instance = runtime.OfficialRuntime("fixture GPU")
    assert instance.Benchmark is module.MemoryManagedBenchmark
    assert instance.config is config
    assert instance.environment["allocator_policy"].endswith("boundaries_v1")
