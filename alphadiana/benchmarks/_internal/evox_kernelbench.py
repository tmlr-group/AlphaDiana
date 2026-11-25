"""Resolve the official KernelBench seed and bind its explicit GPU allocation."""

from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

_RESOLVER = "benchmarks.kernelbench.resolver"
_DATASET = "ScalingIntelligence/KernelBench"
_POSITIVE_INTEGER_SETTINGS = {
    "level",
    "problem_id",
    "num_correct_trials",
    "num_perf_trials",
    "timeout",
}
_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
_GPU_UUID = re.compile(r"GPU-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


@dataclass(frozen=True)
class KernelBenchResolution:
    initial_source: str
    evaluator_path: Path
    env_vars: dict[str, str]


@dataclass(frozen=True)
class KernelBenchGPU:
    image: str
    device: str


def parse_kernelbench_gpu(value: object) -> KernelBenchGPU | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"image", "device"}:
        raise ValueError("KernelBench gpu_mode requires exactly image and device")
    image, device = value["image"], value["device"]
    if not isinstance(image, str) or not _IMAGE_ID.fullmatch(image):
        raise ValueError("KernelBench gpu_mode.image must be a local sha256 image ID")
    if not isinstance(device, str) or not _GPU_UUID.fullmatch(device):
        raise ValueError("KernelBench gpu_mode.device must be an exact NVIDIA GPU UUID")
    return KernelBenchGPU(image=image, device=device)


def _settings(config: dict, overrides: dict) -> dict:
    if config.get("resolver") != _RESOLVER or config.get("enabled") is not True:
        raise ValueError("Expected the enabled official KernelBench resolver")
    if not isinstance(overrides, dict) or set(overrides) - (
        _POSITIVE_INTEGER_SETTINGS | {"gpu"}
    ):
        raise ValueError("Unknown KernelBench problem settings")
    settings = {**config, **overrides}
    if (
        settings.get("use_docker", True) is not True
        or settings.get("eval_mode", "local") != "local"
    ):
        raise ValueError(
            "KernelBench requires local evaluation in an isolated GPU container"
        )
    if (
        settings.get("dataset_src", "huggingface") != "huggingface"
        or settings.get("dataset_name", _DATASET) != _DATASET
    ):
        raise ValueError(
            "KernelBench evaluator requires the official Hugging Face dataset"
        )
    for key in _POSITIVE_INTEGER_SETTINGS & settings.keys():
        if type(settings[key]) is not int or settings[key] < 1:
            raise ValueError(f"KernelBench {key} must be a positive integer")
    if not {"level", "problem_id"} <= settings.keys():
        raise ValueError("KernelBench level and problem_id are required")
    if not isinstance(settings.get("gpu", "H100"), str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}", settings.get("gpu", "H100")
    ):
        raise ValueError("KernelBench gpu must be a GPU model name")
    return settings


def _load_resolver(problem_root: Path):
    config_path = problem_root / "resolver.py"
    if not config_path.is_file() or config_path.is_symlink():
        raise ValueError("The pinned KernelBench resolver.py must be a regular file")
    spec = importlib.util.spec_from_file_location(
        "_alphadiana_kernelbench_resolver", config_path
    )
    if spec is None or spec.loader is None:
        raise ValueError("Cannot import the pinned KernelBench resolver")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.resolver


def resolve_kernelbench(
    problem_root: Path, config: dict, overrides: dict
) -> KernelBenchResolution:
    """Resolve a task from an already verified and import-bound SkyDiscover checkout."""
    settings = _settings(config, overrides)
    resolver = _load_resolver(problem_root)
    with TemporaryDirectory(prefix="alphadiana-kernelbench-") as temporary:
        directory = Path(temporary).resolve()
        result = resolver.resolve(settings, directory)
        seed = Path(result.initial_program_path).resolve()
        if (
            not seed.is_relative_to(directory)
            or not seed.is_file()
            or seed.suffix != ".py"
        ):
            raise ValueError("KernelBench resolver returned an unexpected seed file")
        source = seed.read_bytes().decode("utf-8")
    evaluator = problem_root / "evaluator"
    if Path(result.evaluator_path).resolve() != evaluator or not (
        (evaluator / "Dockerfile").is_file() and (evaluator / "evaluate.sh").is_file()
    ):
        raise ValueError(
            "KernelBench resolver must select its pinned container evaluator"
        )
    env = result.evaluator_env_vars
    expected = {
        "KERNELBENCH_LEVEL": str(settings["level"]),
        "KERNELBENCH_PROBLEM_ID": str(settings["problem_id"]),
        "KERNELBENCH_EVAL_MODE": "local",
        "KERNELBENCH_GPU": settings.get("gpu", "H100"),
        "KERNELBENCH_NUM_CORRECT_TRIALS": str(settings.get("num_correct_trials", 5)),
        "KERNELBENCH_NUM_PERF_TRIALS": str(settings.get("num_perf_trials", 100)),
        "KERNELBENCH_TIMEOUT": str(settings.get("timeout", 300)),
    }
    if env != expected:
        raise ValueError(
            "KernelBench resolver returned an unexpected evaluator environment"
        )
    return KernelBenchResolution(source, evaluator, dict(env))
