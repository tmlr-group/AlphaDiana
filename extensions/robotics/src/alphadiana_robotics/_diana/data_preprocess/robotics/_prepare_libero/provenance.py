"""Pinned official LIBERO source discovery and provenance checks."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_LOAD_AFFECTING_SUFFIXES = frozenset({".py", ".pyi", ".so", ".pyd", ".dylib", ".pth"})
_NON_SOURCE_RUNTIME_ROOTS = (
    Path("libero/datasets"),
    Path("libero/results"),
    Path("libero/videos"),
    Path("libero/logs"),
    Path("libero/libero/datasets"),
    Path("libero/libero/results"),
    Path("libero/libero/videos"),
    Path("libero/libero/logs"),
)


def _git_output(repo_root: Path, *arguments: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), *arguments],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        stderr = getattr(exc, "stderr", b"")
        detail = os.fsdecode(stderr).strip() if stderr else str(exc)
        raise RuntimeError(f"could not inspect catalog source checkout with Git: {detail}") from exc
    return result.stdout


def _is_non_source_runtime_file(relative: Path) -> bool:
    if relative.suffix == ".pyc" and "__pycache__" in relative.parts:
        return True
    return relative.suffix.lower() not in _LOAD_AFFECTING_SUFFIXES and any(
        relative.is_relative_to(root) for root in _NON_SOURCE_RUNTIME_ROOTS
    )


def _verify_source_tree(root: Path) -> None:
    """Require tracked bytes from HEAD while allowing unrelated runtime outputs."""

    index_entries = _git_output(root, "ls-files", "-v", "-z").split(b"\0")
    for entry in (item for item in index_entries if item):
        marker = chr(entry[0])
        if marker == "S" or marker.islower():
            raise RuntimeError(
                f"{root.name} uses assume-unchanged or skip-worktree flags; "
                "cannot verify the pinned source"
            )

    status = _git_output(
        root,
        "status",
        "--porcelain=v1",
        "--untracked-files=no",
        "--ignore-submodules=none",
        "-z",
    )
    if status:
        raise RuntimeError(
            f"{root.name} has tracked or submodule changes; preparation requires "
            "content matching the pinned commit"
        )

    package_relative = Path("libero")
    for ignored_arguments in ((), ("--ignored",)):
        extras = _git_output(
            root,
            "ls-files",
            "--others",
            *ignored_arguments,
            "--exclude-standard",
            "-z",
            "--",
            str(package_relative),
        )
        for raw_relative in (item for item in extras.split(b"\0") if item):
            relative = Path(os.fsdecode(raw_relative))
            if _is_non_source_runtime_file(relative):
                continue
            raise RuntimeError(
                f"{root.name} contains an untracked or ignored file that can affect "
                f"dataset preparation: {relative}"
            )


def verify_pinned_source(root: Path, expected_revision: str) -> str:
    """Verify an explicit LIBERO-family checkout used to regenerate a catalog."""

    root = root.expanduser().resolve()
    package_root = root / "libero" / "libero"
    required = (
        package_root / "benchmark",
        package_root / "bddl_files",
        package_root / "init_files",
        package_root / "assets",
    )
    if not (root / ".git").exists() or any(not path.is_dir() for path in required):
        raise RuntimeError(f"LIBERO catalog source is not a complete Git checkout: {root}")
    revision = os.fsdecode(_git_output(root, "rev-parse", "--verify", "HEAD^{commit}")).strip()
    if revision != expected_revision:
        raise RuntimeError(
            f"{root.name} is at revision {revision!r}, expected {expected_revision!r}; "
            "restore the pinned checkout before preparation"
        )
    _verify_source_tree(root)
    return revision
