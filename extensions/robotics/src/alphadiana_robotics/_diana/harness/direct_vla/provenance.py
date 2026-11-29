"""Measure a stream's simulator runtime and compare it with the supported one.

``runtime_reference.json`` names, per benchmark, the packages that decide
episode outcomes: each pinned either to the Git revision of the clean checkout
it is imported from or, for wheel installs, to its distribution version. The
task's own files are pinned by the SHA-256 digests its benchmark entry carries.
Like ``worker`` and ``native``, this module must not import Diana.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.metadata
import json
import subprocess
from pathlib import Path
from typing import Any

REFERENCE = json.loads(
    Path(__file__).with_name("runtime_reference.json").read_text(encoding="utf-8")
)


class RuntimeMismatch(RuntimeError):
    """The simulator runtime differs from the supported reference."""


def _reference(benchmark: str, source_revision: str | None) -> dict:
    if source_revision is None:
        return REFERENCE[benchmark]
    if benchmark == "robocasa":
        for name in ("robocasa", "robocasa_issue613"):
            reference = REFERENCE[name]
            if source_revision == reference["robocasa"]["revision"]:
                return reference
    raise RuntimeMismatch("unsupported explicit simulator source_revision")


def _git(directory: Path, *arguments: str) -> str | None:
    """Return Git's output inside ``directory``, or None if Git cannot answer."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(directory), *arguments],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def _package(name: str) -> dict[str, Any]:
    """Where a package is imported from, and its version and checkout state."""
    try:
        module = importlib.import_module(name)
    except ImportError as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
    # Namespace packages such as LIBERO's have a search path but no __file__.
    origin = getattr(module, "__file__", None) or next(
        iter(getattr(module, "__path__", ())), None
    )
    if origin is None:
        return {"error": "the imported module has no origin"}
    origin = Path(origin).resolve()
    measured: dict[str, Any] = {
        "origin": str(origin),
        "version": None,
        "wheel_error": "no installed distribution metadata",
    }
    try:
        distribution = importlib.metadata.distribution(name)
        measured["version"] = distribution.version
        measured["wheel_error"] = _wheel_error(distribution, origin)
    except importlib.metadata.PackageNotFoundError:
        pass
    checkout = _git(
        origin if origin.is_dir() else origin.parent, "rev-parse", "--show-toplevel"
    )
    if checkout:
        status = _git(Path(checkout), "status", "--porcelain", "--untracked-files=no")
        measured.update(
            checkout=checkout,
            revision=_git(Path(checkout), "rev-parse", "HEAD"),
            modified=None if status is None else status.splitlines(),
        )
    return measured


def _wheel_error(
    distribution: importlib.metadata.Distribution, origin: Path
) -> str | None:
    """Bind a version to a non-editable wheel that owns the actual import.

    Distribution metadata alone also describes editable installs and unrelated
    wheels shadowed on sys.path. Neither identifies the code being executed.
    Source-revision pins use the checkout evidence instead of this check.
    """
    try:
        if not distribution.read_text("WHEEL"):
            return "not a wheel installation"
        direct_url = json.loads(distribution.read_text("direct_url.json") or "{}")
        if direct_url.get("dir_info", {}).get("editable", False):
            return "editable installation; install the pinned non-editable wheel"
        if not any(
            Path(distribution.locate_file(file)).resolve() == origin
            for file in distribution.files or ()
        ):
            return "import origin is not owned by the installed wheel's RECORD"
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        return f"unreadable wheel provenance: {type(exc).__name__}: {exc}"
    return None


def _file(path: Path) -> dict[str, str]:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1 << 20), b""):
                digest.update(chunk)
    except OSError as exc:
        return {"path": str(path), "error": f"{type(exc).__name__}: {exc}"}
    return {"path": str(path), "sha256": digest.hexdigest()}


def measure(
    benchmark: str, files: dict[str, Path], *, source_revision: str | None = None
) -> dict[str, Any]:
    """Measure the benchmark's reference packages and the task's own files."""
    return {
        "packages": {
            name: _package(name) for name in _reference(benchmark, source_revision)
        },
        "files": {role: _file(path) for role, path in files.items()},
    }


def mismatches(
    benchmark: str,
    measured: dict[str, Any],
    expected_files: dict[str, str],
    *,
    source_revision: str | None = None,
) -> list[str]:
    """Every difference between the measured runtime and the supported one."""
    problems = []
    for name, expected in _reference(benchmark, source_revision).items():
        found = measured["packages"][name]
        if "error" in found:
            problems.append(f"{name}: {found['error']}")
        elif "revision" in expected:
            if found.get("revision") != expected["revision"]:
                where = found.get("revision") or "no Git checkout"
                problems.append(
                    f"{name} from {found['origin']}: expected revision "
                    f"{expected['revision']}, found {where}"
                )
            elif found.get("modified") != []:
                problems.append(
                    f"{name} checkout {found['checkout']} has modified tracked files"
                )
        elif found["version"] != expected["version"]:
            problems.append(
                f"{name} from {found['origin']}: expected version "
                f"{expected['version']}, found {found['version']}"
            )
        elif found.get("wheel_error", "wheel provenance was not measured") is not None:
            problems.append(
                f"{name} from {found['origin']}: "
                f"{found.get('wheel_error', 'wheel provenance was not measured')}"
            )
    for role in sorted(set(expected_files) | set(measured["files"])):
        found = measured["files"].get(role, {})
        if role not in expected_files:
            problems.append(f"{role} file {found['path']} has no reference digest")
        elif "sha256" not in found:
            problems.append(f"{role} file: {found.get('error', 'not measured')}")
        elif found["sha256"] != expected_files[role]:
            problems.append(
                f"{role} file {found['path']}: expected SHA-256 "
                f"{expected_files[role]}, found {found['sha256']}"
            )
    return problems
