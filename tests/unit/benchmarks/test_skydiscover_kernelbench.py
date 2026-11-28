"""KernelBench resolver and GPU launch contracts without a GPU or container runtime."""

import importlib
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from alphadiana.benchmarks.skydiscover._problems.kernelbench import (
    parse_kernelbench_gpu,
    resolve_kernelbench,
)

_GPU = "GPU-01234567-1234-5678-9abc-0123456789ab"
_IMAGE = "sha256:" + "a" * 64
_SEED = "b" * 64
_SETTINGS = {
    "resolver": "benchmarks.kernelbench.resolver",
    "enabled": True,
    "use_docker": True,
    "level": 1,
    "problem_id": 1,
}
_ENV = {
    "KERNELBENCH_LEVEL": "2",
    "KERNELBENCH_PROBLEM_ID": "11",
    "KERNELBENCH_EVAL_MODE": "local",
    "KERNELBENCH_GPU": "H100",
    "KERNELBENCH_NUM_CORRECT_TRIALS": "5",
    "KERNELBENCH_NUM_PERF_TRIALS": "100",
    "KERNELBENCH_TIMEOUT": "300",
}


@pytest.fixture
def evaluator_dir(tmp_path):
    directory = tmp_path / "evaluator"
    directory.mkdir()
    for name in ("Dockerfile", "evaluate.sh", "evaluator.py", "wrapper.py"):
        (directory / name).write_text(name, encoding="utf-8")
    return directory


def test_resolves_selected_problem_with_pinned_resolver(evaluator_dir):
    resolver = evaluator_dir.parent / "resolver.py"
    resolver.write_text(
        "from pathlib import Path\n"
        "from types import SimpleNamespace\n"
        "class Resolver:\n"
        "    def resolve(self, config, directory):\n"
        "        seed = directory / 'seed.py'\n"
        "        seed.write_bytes(b'# EVOLVE-BLOCK-START\\nclass Model: pass\\n# EVOLVE-BLOCK-END')\n"
        f"        env = {_ENV!r}\n"
        "        env['KERNELBENCH_LEVEL'] = str(config['level'])\n"
        "        env['KERNELBENCH_PROBLEM_ID'] = str(config['problem_id'])\n"
        "        return SimpleNamespace(initial_program_path=str(seed),\n"
        "            evaluator_path=str(Path(__file__).parent / 'evaluator'), evaluator_env_vars=env)\n"
        "resolver = Resolver()\n",
        encoding="utf-8",
    )
    resolved = resolve_kernelbench(
        evaluator_dir.parent, _SETTINGS, {"level": 2, "problem_id": 11}
    )

    assert "class Model: pass" in resolved.initial_source
    assert resolved.evaluator_path == evaluator_dir
    assert resolved.env_vars == _ENV
    assert sorted(
        path.name
        for path in evaluator_dir.parent.iterdir()
        if path.name != "__pycache__"
    ) == ["evaluator", "resolver.py"]


@pytest.mark.parametrize(
    ("settings", "overrides", "message"),
    [
        ({**_SETTINGS, "resolver": "untrusted"}, {}, "enabled official"),
        ({**_SETTINGS, "use_docker": False}, {}, "isolated GPU container"),
        ({**_SETTINGS, "eval_mode": "modal"}, {}, "isolated GPU container"),
        ({**_SETTINGS, "dataset_name": "other"}, {}, "official Hugging Face dataset"),
        (_SETTINGS, {"level": True}, "positive integer"),
        (_SETTINGS, {"gpu": "--all"}, "model name"),
        (_SETTINGS, {"evaluator": "foreign"}, "Unknown KernelBench problem settings"),
    ],
)
def test_refuses_invalid_configuration_before_resolution(
    tmp_path, settings, overrides, message
):
    with pytest.raises(ValueError, match=message):
        resolve_kernelbench(tmp_path, settings, overrides)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (True, "requires exactly"),
        ({"image": "latest", "device": _GPU}, "sha256 image ID"),
        ({"image": _IMAGE, "device": "all"}, "exact NVIDIA GPU UUID"),
        ({"image": _IMAGE, "device": _GPU, "network": True}, "requires exactly"),
    ],
)
def test_requires_immutable_image_and_one_device(value, message):
    with pytest.raises(ValueError, match=message):
        parse_kernelbench_gpu(value)


@pytest.fixture
def gpu_module(monkeypatch, tmp_path):
    class ContainerizedEvaluator:
        def __init__(self, benchmark_dir, config, max_concurrent, env_vars):
            assert max_concurrent == 1
            self.benchmark_dir = benchmark_dir
            self.config = config
            self.program_suffix = ".py"
            self.env_vars = env_vars
            self.image_tag = self._build_image()
            self.container_id = self._start_container()

        def _parse_output(self, text):
            return SimpleNamespace(metrics=json.loads(text), artifacts={})

    package = "alphadiana.benchmarks.skydiscover._problems"
    modules = [
        f"{package}.{name}"
        for name in ("podman", "gpu_podman", "kernelbench_podman")
    ]
    for name in modules:
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(
        sys.modules,
        "skydiscover.evaluation.container_evaluator",
        SimpleNamespace(ContainerizedEvaluator=ContainerizedEvaluator),
    )
    monkeypatch.setitem(
        sys.modules,
        "skydiscover.evaluation.evaluation_result",
        SimpleNamespace(EvaluationResult=SimpleNamespace),
    )
    module = importlib.import_module(modules[-1])
    shared = importlib.import_module(modules[1])
    monkeypatch.setattr(shared, "gettempdir", lambda: str(tmp_path))
    yield SimpleNamespace(kernelbench=module, shared=shared)
    for name in modules:
        sys.modules.pop(name, None)


def _evaluator(gpu_module, evaluator_dir):
    return gpu_module.kernelbench.KernelBenchPodmanEvaluator(
        str(evaluator_dir),
        SimpleNamespace(timeout=45),
        gpu=parse_kernelbench_gpu({"image": _IMAGE, "device": _GPU}),
        env_vars=_ENV,
        seed_sha256=_SEED,
    )


def _podman_output(arguments, gpu_model=f"{_GPU}, NVIDIA H100 80GB HBM3\n"):
    assert arguments[:2] == ["podman", "--remote=false"]
    if "nvidia-smi" in arguments:
        return gpu_model
    if "/benchmark/evaluate.sh" in arguments:
        return '{"combined_score": 1.73}'
    return {"info": "true\n", "run": "container-fixture\n"}.get(arguments[2], "")


def test_gpu_transport_preserves_the_official_score(
    monkeypatch, gpu_module, evaluator_dir
):
    calls = []

    def run(arguments, **kwargs):
        calls.append((arguments[2:], kwargs))
        return SimpleNamespace(stdout=_podman_output(arguments), stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    evaluator = _evaluator(gpu_module, evaluator_dir)
    try:
        with pytest.raises(RuntimeError, match="already owns GPU"):
            _evaluator(gpu_module, evaluator_dir)
        result = evaluator._run_container("class ModelNew: pass", "train")
    finally:
        evaluator.close()

    assert evaluator.gpu_model == "NVIDIA H100 80GB HBM3"
    assert result.metrics == {"combined_score": 1.73}
    launch = calls[1][0]
    assert launch[0] == "run" and launch[-2] == _IMAGE
    assert f"nvidia.com/gpu={_GPU}" in launch
    assert {
        "--network=none",
        "--pull=never",
        "HF_HUB_OFFLINE=1",
        "KERNELBENCH_PROBLEM_ID=11",
    } <= set(launch)
    assert all("build" not in args for args, _ in calls)
    preflight = calls[3][0]
    assert preflight[-1] == _SEED
    assert set(json.loads(preflight[-2])) == {
        "evaluate.sh",
        "evaluator.py",
        "wrapper.py",
        "run_and_check.py",
    }
    assert calls[-1][0] == ["rm", "--force", "--ignore", "container-fixture"]
    _evaluator(gpu_module, evaluator_dir).close()


def test_wrong_gpu_fails_before_candidate_and_releases_container(
    monkeypatch, gpu_module, evaluator_dir
):
    calls = []

    def run(arguments, **_kwargs):
        calls.append(arguments[2:])
        return SimpleNamespace(
            stdout=_podman_output(arguments, f"{_GPU}, NVIDIA A100\n"), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match="requested GPU H100"):
        _evaluator(gpu_module, evaluator_dir)
    assert calls[-1] == ["rm", "--force", "--ignore", "container-fixture"]
    assert all("/benchmark/evaluate.sh" not in args for args in calls)
    fd = gpu_module.shared._acquire_gpu_lock(_GPU)
    gpu_module.shared.os.close(fd)


@pytest.mark.parametrize(
    ("task", "model"),
    [
        ("vecadd", "H100"),
        ("grayscale", "H100"),
        ("trimul", "H100"),
        ("mla_decode", "H200"),
    ],
)
def test_gpu_mode_passes_official_evaluator_and_cascade(
    monkeypatch, gpu_module, tmp_path, task, model
):
    bench = tmp_path / "benchmarks/gpu_mode"
    source = tmp_path / "skydiscover"
    for root, files in (
        (bench, ("shared_eval.py", f"{task}/evaluator.py", f"{task}/reference.py")),
        (
            source,
            (
                "config.py",
                "evaluation/__init__.py",
                "evaluation/evaluator.py",
                "evaluation/evaluation_result.py",
            ),
        ),
    ):
        for name in files:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")
    calls = []

    def run(arguments, **_kwargs):
        calls.append(arguments[2:])
        if gpu_module.shared._EVALUATE_GPU_MODE in arguments:
            return SimpleNamespace(stdout='{"combined_score": 8.25}', stderr="")
        return SimpleNamespace(
            stdout=_podman_output(arguments, f"{_GPU}, NVIDIA {model}\n"), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", run)
    config = SimpleNamespace(
        timeout=60,
        file_suffix=".py",
        max_retries=3,
        cascade_evaluation=True,
        cascade_thresholds=[0.4, 0.3],
    )
    evaluator = gpu_module.shared.GPUModePodmanEvaluator(
        str(bench / task / "evaluator.py"),
        config,
        gpu=parse_kernelbench_gpu({"image": _IMAGE, "device": _GPU}),
    )
    try:
        result = evaluator._run_container(
            "def custom_kernel(data): return data", "train"
        )
    finally:
        evaluator.close()
    assert result.metrics == {"combined_score": 8.25}
    assert "GPUMODE_USE_MODAL=false" in calls[1]
    preflight = calls[3]
    assert set(json.loads(preflight[-2])) == {
        "shared_eval.py",
        f"{task}/evaluator.py",
        f"{task}/reference.py",
    }
    score_command = next(
        call for call in calls if gpu_module.shared._EVALUATE_GPU_MODE in call
    )
    assert json.loads(score_command[-1]) == {
        "evaluation_file": f"/benchmark/{task}/evaluator.py",
        "file_suffix": ".py",
        "timeout": 60,
        "max_retries": 3,
        "cascade_evaluation": True,
        "cascade_thresholds": [0.4, 0.3],
    }
