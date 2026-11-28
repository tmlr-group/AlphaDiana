"""Admit immutable official assets and invoke a separate trusted evaluator worker."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import tempfile
from pathlib import Path

from alphacore.identity import component_identity as core_identity
import alphadiana.harness.native_program as native_program
from alphadiana.harness.native_program import cleanup_native_processes

from .official import verify_official
from .process import cleanup, run_owned

PROFILE = "macos-python-ahc027-v1"
ARCHIVE_SHA256 = "f557d24377e00d105d6d2a0c5c5413166b6fe87662bdea5b4f163e0b64f21e1b"
ALE_REVISION = "f7d927906dc1dcd860ee086e4560d576438b1354"


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def regular_file(value, name):
    path = Path(value)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError(f"Native ALE {name} must be an absolute regular file")
    return path.resolve()


class NativeALEProfile:
    """No ambient asset discovery, compiler builds or model work during admission."""

    def __init__(self, config):
        verify_official()
        if set(config) - {"library_path"} != {
            "python",
            "archive",
            "tools_receipt",
            "tools_receipt_sha256",
        }:
            raise ValueError(
                "Native ALE requires exactly python/archive/tools_receipt/tools_receipt_sha256"
            )
        if platform.system() != "Darwin" or platform.machine() != "arm64":
            raise ValueError("Native ALE requires Apple Silicon macOS")
        self.config = dict(config)
        self.python = Path(config["python"])
        if (
            not self.python.is_absolute()
            or not self.python.is_file()
            or not os.access(self.python, os.X_OK)
        ):
            raise ValueError("Native ALE python must be an absolute executable path")
        self.archive = regular_file(config["archive"], "archive")
        self.receipt_path = regular_file(config["tools_receipt"], "tools_receipt")
        if (
            self.archive.name != "ahc027.zip"
            or file_digest(self.archive) != ARCHIVE_SHA256
        ):
            raise ValueError(
                "Native ALE requires the unchanged official ahc027 archive"
            )
        if file_digest(self.receipt_path) != config["tools_receipt_sha256"]:
            raise ValueError("Native ALE tool receipt digest mismatch")
        receipt = json.loads(self.receipt_path.read_text())
        if (
            receipt.get("profile") != PROFILE
            or receipt.get("archive_sha256") != ARCHIVE_SHA256
        ):
            raise ValueError("Native ALE tool receipt profile/archive mismatch")
        library = config.get("library_path")
        self.library = None
        library_hashes = {}
        if library is not None:
            self.library = Path(library)
            if not self.library.is_absolute() or not self.library.is_dir():
                raise ValueError(
                    "Native ALE library_path must be an absolute directory"
                )
            self.library = self.library.resolve()
            library_hashes = {
                path.name: file_digest(path)
                for path in sorted(self.library.glob("*.dylib"))
                if path.is_file()
            }
            if not library_hashes:
                raise ValueError(
                    "Native ALE library_path contains no dynamic libraries"
                )
        self.tools = {}
        for name in ("gen", "tester", "vis"):
            path = regular_file(str(self.receipt_path.parent / name), name)
            if file_digest(path) != receipt["binaries"][name] or not os.access(
                path, os.X_OK
            ):
                raise ValueError(f"Native ALE {name} does not match the tool receipt")
            self.tools[name] = path
        self.identity = {
            "profile": PROFILE,
            "archive_sha256": ARCHIVE_SHA256,
            "ale_revision": ALE_REVISION,
            "tools_receipt_sha256": config["tools_receipt_sha256"],
            "python_sha256": file_digest(self.python),
            "adapter_sha256": {
                name: file_digest(Path(__file__).with_name(name))
                for name in ("worker.py", "profile.py", "official.py", "process.py")
            },
            "benchmark_sha256": file_digest(
                Path(__file__).parent.parent / "ale_bench.py"
            ),
            "library_sha256": library_hashes,
            "core_component": core_identity(),
            "candidate_runner_sha256": {
                path.name: file_digest(path)
                for path in sorted(Path(native_program.__file__).parent.glob("*.py"))
            },
            "case_time": "per-case wall deadline; Python startup excluded",
            "memory": "reactive RSS including Python runtime; no cgroup hard quota",
            "cpu": "single candidate process; no hard CPU core allocation",
        }
        self.digest = hashlib.sha256(
            json.dumps(self.identity, sort_keys=True).encode()
        ).hexdigest()

    def invoke(
        self,
        action,
        *,
        lite_version,
        code=None,
        evaluation_mode=None,
        timeout=300,
        failure_score=-1e9,
    ):
        request = {
            "action": action,
            "native": self.config,
            "lite_version": lite_version,
            "code": code,
            "evaluation_mode": evaluation_mode,
            "failure_score": failure_score,
        }
        root = Path(tempfile.mkdtemp(prefix="diana-ale-native-")).resolve()
        try:
            control = root / "control"
            control.mkdir(mode=0o700)
            leases = root / "leases"
            leases.mkdir(mode=0o700)
            request["control_root"] = str(control)
            request["trusted_root"] = str(leases)
            env = {
                key: os.environ[key] for key in ("PATH", "LANG") if key in os.environ
            }
            env.update(
                TMPDIR=str(root),
                ALE_BENCH_DATA=str(self.archive.parent),
                ALE_BENCH_CACHE=str(root / "cache"),
                PYTHONDONTWRITEBYTECODE="1",
            )
            if self.library is not None:
                env["DYLD_LIBRARY_PATH"] = str(self.library)
            result = run_owned(
                [
                    str(self.python),
                    "-I",
                    "-m",
                    "alphadiana.benchmarks.ale.native.worker",
                ],
                cwd=root,
                env=env,
                timeout=timeout,
                input_text=json.dumps(request),
                control_root=leases,
            )
            response = json.loads(result.stdout)
            if response.get("profile_digest") != self.digest:
                raise RuntimeError(
                    "Native ALE worker identity differs from admitted profile"
                )
            return response
        finally:
            try:
                try:
                    cleanup(root / "leases")
                finally:
                    cleanup_native_processes(root / "control")
            except BaseException as exc:
                # Never discard the exact ownership records after failed cleanup.
                raise RuntimeError(
                    f"Native ALE cleanup incomplete; records retained at {root}"
                ) from exc
            else:
                shutil.rmtree(root)
