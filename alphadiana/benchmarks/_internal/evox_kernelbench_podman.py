"""Run the official KernelBench evaluator on a specifically assigned local GPU."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .evox_kernelbench import KernelBenchGPU
from .evox_gpu_podman import OfflineGPUPodmanEvaluator

_RUN_AND_CHECK_SHA256 = (
    "6c88e6988e36c7f5fedba1bb20b3232ed338f83af757b9176bc9284465eade27"
)
_VERIFY_IMAGE = """\
import hashlib
import json
import sys
from pathlib import Path

import torch
from kernelbench.dataset import construct_kernelbench_dataset

for filename, expected in json.loads(sys.argv[1]).items():
    actual = hashlib.sha256((Path('/benchmark') / filename).read_bytes()).hexdigest()
    if actual != expected:
        raise RuntimeError(f'KernelBench image differs from the pinned {filename}')

if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
    raise RuntimeError('KernelBench requires exactly one visible CUDA device')

dataset = construct_kernelbench_dataset(
    level=int(os.environ['KERNELBENCH_LEVEL']),
    source='huggingface',
    dataset_name='ScalingIntelligence/KernelBench',
)
source = dataset.get_problem_by_id(int(os.environ['KERNELBENCH_PROBLEM_ID'])).code
if 'EVOLVE-BLOCK-START' not in source:
    source = f'# EVOLVE-BLOCK-START\\n{source}\\n# EVOLVE-BLOCK-END'
if hashlib.sha256(source.encode('utf-8')).hexdigest() != sys.argv[2]:
    raise RuntimeError('KernelBench evaluator dataset differs from the resolved seed')
"""


class KernelBenchPodmanEvaluator(OfflineGPUPodmanEvaluator):
    """Run the official KernelBench resolver task in the prepared GPU image."""

    def __init__(
        self,
        benchmark_dir: str,
        config,
        *,
        gpu: KernelBenchGPU,
        env_vars: dict[str, str],
        seed_sha256: str,
    ) -> None:
        self.seed_sha256 = seed_sha256
        super().__init__(
            benchmark_dir,
            config,
            gpu=gpu,
            env_vars=env_vars,
            expected_model=env_vars["KERNELBENCH_GPU"],
        )

    def _verify_evaluator(self, container: str) -> None:
        digests = {
            filename: hashlib.sha256(
                (Path(self.benchmark_dir) / filename).read_bytes()
            ).hexdigest()
            for filename in ("evaluate.sh", "evaluator.py", "wrapper.py")
        }
        digests["run_and_check.py"] = _RUN_AND_CHECK_SHA256
        self._podman(
            "exec",
            container,
            "python",
            "-c",
            _VERIFY_IMAGE,
            json.dumps(digests),
            self.seed_sha256,
            timeout=self.config.timeout,
        )
