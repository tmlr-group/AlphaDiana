"""Own a local NVIDIA device while running a pinned SkyDiscover evaluator."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import uuid
from pathlib import Path
from tempfile import gettempdir

from .evox_kernelbench import KernelBenchGPU
from .evox_podman import PodmanEvaluator

_GPU_MODE_HARDWARE = {
    "vecadd": "H100",
    "grayscale": "H100",
    "trimul": "H100",
    "mla_decode": "H200",
}
_VERIFY_GPU_MODE = """\
import hashlib
import json
import sys
from pathlib import Path

import skydiscover
import torch
import triton

def verify(directory, files):
    for filename, expected in files.items():
        if hashlib.sha256((directory / filename).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f'GPU Mode image differs from the pinned {filename}')

verify(Path('/benchmark'), json.loads(sys.argv[1]))
verify(Path(skydiscover.__file__).parent, json.loads(sys.argv[2]))
if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
    raise RuntimeError('GPU Mode requires exactly one visible CUDA device')
"""
_EVALUATE_GPU_MODE = """\
import asyncio
import contextlib
import json
import sys
from pathlib import Path

from skydiscover.config import EvaluatorConfig
from skydiscover.evaluation import create_evaluator

candidate, mode = Path(sys.argv[1]), sys.argv[2]
with contextlib.redirect_stdout(sys.stderr):
    config = EvaluatorConfig(**json.loads(sys.argv[3]))
    evaluator = create_evaluator(config, max_concurrent=1)
    result = asyncio.run(evaluator.evaluate_program(
        candidate.read_text(encoding='utf-8'), candidate.stem, mode=mode
    ))
    artifacts = dict(result.artifacts)
    if isinstance(result.metrics.get('error'), str):
        artifacts.setdefault('error', result.metrics['error'])
print(json.dumps({'status': 'success', 'metrics': result.metrics, 'artifacts': artifacts}))
"""


def _acquire_gpu_lock(device: str) -> int:
    root = Path(gettempdir()) / f"alphadiana-evox-gpu-{os.getuid()}"
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise RuntimeError("EvoX GPU lock directory is not private to the current user")
    fd = os.open(root / f"{device}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        os.close(fd)
        raise RuntimeError(f"EvoX evaluation already owns GPU {device}") from exc
    except OSError:
        os.close(fd)
        raise
    return fd


class OfflineGPUPodmanEvaluator(PodmanEvaluator):
    """Own an offline GPU container and its assigned device for one score."""

    def __init__(
        self,
        benchmark_dir: str,
        config,
        *,
        gpu: KernelBenchGPU,
        env_vars: dict[str, str],
        expected_model: str,
    ) -> None:
        self.gpu = gpu
        self.expected_model = expected_model
        self.gpu_model: str | None = None
        self._gpu_lock: int | None = _acquire_gpu_lock(gpu.device)
        try:
            super().__init__(
                benchmark_dir,
                config,
                max_concurrent=1,
                env_vars={
                    **env_vars,
                    "HF_HUB_OFFLINE": "1",
                    "HF_DATASETS_OFFLINE": "1",
                },
            )
        except BaseException:
            self.close()
            raise

    def _podman(self, *arguments, input=None, timeout=30):
        return super()._podman(
            "--remote=false", *arguments, input=input, timeout=timeout
        )

    def _build_image(self):
        return self.gpu.image

    def _start_container(self):
        rootless = self._podman("info", "--format", "{{.Host.Security.Rootless}}")
        if rootless.stdout.strip() != "true":
            raise RuntimeError("EvoX GPU evaluation requires rootless local Podman")
        name = f"alphadiana-evox-gpu-{self.gpu.device.lower()}"
        owner_label = f"io.alphadiana.evox-gpu.owner={uuid.uuid4().hex}"
        arguments = [
            "run",
            "--detach",
            "--rm",
            "--name",
            name,
            "--label",
            owner_label,
            "--pull=never",
            "--network=none",
            "--http-proxy=false",
            "--cap-drop=all",
            "--security-opt=no-new-privileges",
            "--device",
            f"nvidia.com/gpu={self.gpu.device}",
        ]
        for key, value in self.env_vars.items():
            arguments.extend(["--env", f"{key}={value}"])
        arguments.extend(["--entrypoint", "sleep", self.image_tag, "infinity"])
        try:
            container = self._podman(*arguments).stdout.strip()
        except subprocess.TimeoutExpired:
            self._remove_startup_container(owner_label)
            raise
        if not container:
            self._remove_startup_container(owner_label)
            raise RuntimeError(
                "Podman did not return an EvoX GPU evaluator container ID"
            )
        self.container_id = container
        self._verify_container(container)
        self._verify_evaluator(container)
        return container

    def _remove_startup_container(self, owner_label: str) -> None:
        found = self._podman(
            "ps", "--all", "--filter", f"label={owner_label}", "--format", "{{.ID}}"
        )
        for container in found.stdout.split():
            self._podman("rm", "--force", "--ignore", container)

    def _verify_container(self, container: str) -> None:
        report = self._podman(
            "exec",
            container,
            "nvidia-smi",
            "--query-gpu=uuid,name",
            "--format=csv,noheader",
        ).stdout.strip()
        device, separator, model = report.partition(",")
        if not separator or "\n" in report or device.strip() != self.gpu.device:
            raise RuntimeError(
                "EvoX GPU container did not expose exactly the assigned GPU"
            )
        expected_model = self.expected_model
        if any(
            not re.search(rf"\b{re.escape(part)}\b", model, re.I)
            for part in expected_model.split("-")
        ):
            raise RuntimeError(
                f"EvoX requested GPU {expected_model}, found {model.strip()}"
            )
        self.gpu_model = model.strip()

    def _verify_evaluator(self, container: str) -> None:
        raise NotImplementedError

    def close(self):
        try:
            container = getattr(self, "container_id", None)
            if container is not None:
                self._podman("rm", "--force", "--ignore", container)
                self.container_id = None
        finally:
            fd = getattr(self, "_gpu_lock", None)
            if fd is not None:
                self._gpu_lock = None
                os.close(fd)


class GPUModePodmanEvaluator(OfflineGPUPodmanEvaluator):
    """Run a pinned standalone GPU Mode evaluator with its original cascade."""

    def __init__(self, evaluator_path: str, config, *, gpu: KernelBenchGPU) -> None:
        evaluator = Path(evaluator_path)
        self.task = evaluator.parent.name
        if (
            evaluator.name != "evaluator.py"
            or self.task not in _GPU_MODE_HARDWARE
            or tuple(evaluator.parts[-4:-2]) != ("benchmarks", "gpu_mode")
        ):
            raise ValueError(
                "Expected one of the pinned SkyDiscover GPU Mode evaluators"
            )
        self.source_root = evaluator.parents[3]
        super().__init__(
            str(evaluator.parents[1]),
            config,
            gpu=gpu,
            expected_model=_GPU_MODE_HARDWARE[self.task],
            env_vars={"GPUMODE_USE_MODAL": "false"},
        )

    def _verify_evaluator(self, container: str) -> None:
        task_files = (
            "shared_eval.py",
            f"{self.task}/evaluator.py",
            f"{self.task}/reference.py",
        )
        engine_files = (
            "config.py",
            "evaluation/__init__.py",
            "evaluation/evaluator.py",
            "evaluation/evaluation_result.py",
        )
        task = {
            name: hashlib.sha256(
                (Path(self.benchmark_dir) / name).read_bytes()
            ).hexdigest()
            for name in task_files
        }
        engine = {
            name: hashlib.sha256(
                (self.source_root / "skydiscover" / name).read_bytes()
            ).hexdigest()
            for name in engine_files
        }
        self._podman(
            "exec",
            container,
            "python",
            "-I",
            "-B",
            "-c",
            _VERIFY_GPU_MODE,
            json.dumps(task),
            json.dumps(engine),
            timeout=self.config.timeout,
        )

    def _evaluation_command(self, candidate, mode):
        options = {
            "evaluation_file": f"/benchmark/{self.task}/evaluator.py",
            "file_suffix": self.config.file_suffix,
            "timeout": self.config.timeout,
            "max_retries": self.config.max_retries,
            "cascade_evaluation": self.config.cascade_evaluation,
            "cascade_thresholds": self.config.cascade_thresholds,
        }
        return [
            "python",
            "-I",
            "-B",
            "-c",
            _EVALUATE_GPU_MODE,
            candidate,
            mode,
            json.dumps(options),
        ]
