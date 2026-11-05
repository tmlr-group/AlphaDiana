"""Linux-only launch boundary for untrusted native Python workers.

Bubblewrap supplies an empty filesystem and private namespaces. A hash-bound
preload constructor then installs seccomp before interpreter startup, allowing
threads but not subprocesses, later exec, sockets or namespace changes. The
credential-owning broker and evaluator never enter this sandbox.
"""

from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path

_SOURCE = Path(__file__).with_name("_linux_restrict.c")
_POLICY = "bwrap-private-namespaces-readonly-root-thread-only-seccomp-v1"
_ENVIRONMENT_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_CONSTRUCTOR = Path("/_diana_guard/restrict.so")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _path(value: Path) -> Path:
    value = Path(value)
    if not value.is_absolute() or ".." in value.parts or "\x00" in str(value):
        raise ValueError("Sandbox paths must be explicit absolute paths")
    value.lstat()
    return value


def _grant(path: Path) -> list[Path]:
    """Keep lexical and canonical aliases without exposing their sibling files."""
    path = _path(path)
    resolved = path.resolve(strict=True)
    forbidden = {
        Path("/"),
        Path("/home"),
        Path("/Users"),
        Path("/root"),
        Path("/tmp"),
        Path("/var"),
        Path("/var/tmp"),
        Path("/run"),
        Path("/etc"),
        Path("/mnt"),
        Path("/mnt/data"),
        Path("/mnt/workspace"),
        Path("/data"),
        Path("/data0"),
        Path("/data1"),
        Path.home().resolve(),
    }
    for item in (path, resolved):
        if item in forbidden or item in Path.home().resolve().parents:
            raise ValueError(
                "Sandbox software grants cannot expose a broad host directory"
            )
        if not (item.is_dir() or item.is_file()):
            raise ValueError(
                "Sandbox grants must contain only software files or directories"
            )
    return list(dict.fromkeys((path, resolved)))


class LinuxSandbox:
    """Prepare once and retain this instance until all returned commands exit.

    Compilation is trusted setup, never candidate work. The constructor library
    must never be loaded into the controller: it is only preloaded into the
    final, already namespaced untrusted interpreter.
    """

    def __init__(self):
        if sys.platform != "linux":
            raise RuntimeError("Linux sandbox requires Linux and bubblewrap")
        bwrap, compiler = shutil.which("bwrap"), shutil.which("cc")
        if not bwrap or not compiler:
            raise RuntimeError("Linux sandbox requires bubblewrap and a C compiler")
        self._bwrap = Path(bwrap).resolve(strict=True)
        self._temporary = tempfile.TemporaryDirectory(prefix="diana-linux-guard-")
        self._closed = False
        self._library = Path(self._temporary.name) / "restrict.so"
        try:
            compiled = subprocess.run(
                [
                    compiler,
                    "-std=c11",
                    "-shared",
                    "-fPIC",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-Wl,--build-id=none",
                    "-o",
                    str(self._library),
                    str(_SOURCE),
                    "-ldl",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=30,
                env={"PATH": os.defpath, "LANG": "C"},
            )
            if compiled.returncode or not self._library.is_file():
                raise RuntimeError(
                    "Cannot compile the required Linux seccomp constructor"
                )
            self._library.chmod(0o500)
            version = subprocess.run(
                [str(self._bwrap), "--version"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5,
                env={"PATH": os.defpath, "LANG": "C"},
            )
            if version.returncode:
                raise RuntimeError("Cannot establish bubblewrap runtime identity")
            self._identity = {
                "schema": "alphadiana.linux-sandbox.v1",
                "policy": _POLICY,
                "bwrap": str(self._bwrap),
                "bwrap_sha256": _digest(self._bwrap),
                "bwrap_version": version.stdout.decode(
                    "utf-8", errors="replace"
                ).strip()[:200],
                "constructor_source_sha256": _digest(_SOURCE),
                "launcher_sha256": _digest(Path(__file__)),
                "constructor_sha256": _digest(self._library),
                "machine": platform.machine(),
                "kernel": platform.release(),
            }
        except BaseException:
            self._temporary.cleanup()
            raise

    @property
    def identity(self):
        if self._closed:
            raise RuntimeError("Linux sandbox is closed")
        if (
            _digest(self._library) != self._identity["constructor_sha256"]
            or _digest(self._bwrap) != self._identity["bwrap_sha256"]
            or _digest(_SOURCE) != self._identity["constructor_source_sha256"]
            or _digest(Path(__file__)) != self._identity["launcher_sha256"]
        ):
            raise RuntimeError(
                "Linux sandbox implementation changed after identity binding"
            )
        return dict(self._identity)

    def close(self):
        """Release the guard built and owned by this sandbox instance."""
        if not self._closed:
            self._temporary.cleanup()
            self._closed = True

    def command(
        self,
        executable: Path,
        args: list[str],
        *,
        readonly: Iterable[Path],
        scratch: Path,
        environment: Mapping[str, str],
    ) -> list[str]:
        _ = self.identity
        executable = _path(executable)
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ValueError("Sandbox executable is unavailable")
        if not isinstance(args, list) or any(
            not isinstance(v, str) or "\x00" in v for v in args
        ):
            raise ValueError("Sandbox arguments must be string arguments without NUL")
        scratch = _path(scratch)
        status = scratch.lstat()
        if (
            not stat.S_ISDIR(status.st_mode)
            or status.st_uid != os.getuid()
            or stat.S_IMODE(status.st_mode) & 0o077
        ):
            raise ValueError("Sandbox scratch must be an owned private directory")
        scratch = scratch.resolve(strict=True)
        roots = set(_grant(executable))
        for supplied in readonly:
            roots.update(_grant(supplied))
        for path in ("/usr/lib", "/usr/lib64", "/lib", "/lib64"):
            if Path(path).exists():
                roots.update(_grant(Path(path)))
        for path in ("/etc/ld.so.cache", "/etc/localtime"):
            if Path(path).is_file():
                roots.add(Path(path))
        if any(scratch == root or scratch.is_relative_to(root) for root in roots):
            raise ValueError("Sandbox scratch overlaps a readable software root")
        if scratch == _CONSTRUCTOR.parent or scratch.is_relative_to(
            _CONSTRUCTOR.parent
        ):
            raise ValueError("Sandbox scratch overlaps its trusted constructor")
        argv = [
            str(self._bwrap),
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--cap-drop",
            "ALL",
            "--clearenv",
        ]
        for root in sorted(roots, key=lambda value: (len(value.parts), str(value))):
            argv.extend(("--ro-bind", str(root), str(root)))
        # LD_PRELOAD splits filenames on spaces; use a fixed namespace-local
        # alias even when the caller's private temporary directory is Unicode/spaced.
        argv.extend(("--ro-bind", str(self._library), str(_CONSTRUCTOR)))
        argv.extend(("--proc", "/proc", "--remount-ro", "/proc", "--dir", "/dev"))
        argv.extend(("--dev-bind", "/dev/null", "/dev/null"))
        for device in ("/dev/random", "/dev/urandom"):
            argv.extend(("--dev-bind", device, device, "--remount-ro", device))
        argv.extend(("--bind", str(scratch), str(scratch), "--chdir", str(scratch)))
        for key, value in sorted(environment.items()):
            if (
                not isinstance(key, str)
                or not _ENVIRONMENT_KEY.fullmatch(key)
                or key.startswith("LD_")
                or not isinstance(value, str)
                or "\x00" in value
            ):
                raise ValueError("Invalid or loader-controlled sandbox environment")
            argv.extend(("--setenv", key, value))
        argv.extend(
            (
                "--setenv",
                "HOME",
                str(scratch),
                "--setenv",
                "TMPDIR",
                str(scratch),
                "--setenv",
                "LD_PRELOAD",
                str(_CONSTRUCTOR),
                "--remount-ro",
                "/",
                "--",
                str(executable),
                *args,
            )
        )
        return argv
