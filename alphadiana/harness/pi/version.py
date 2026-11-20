"""The Pi version Diana pins, and the version a host-process Pi actually runs.

The Podman image installs Pi from ``_native/deploy/package-lock.json``; a
host-process Pi must be that same version, or the two runtimes differ in tool,
context and provider behaviour.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

_LOCK = Path(__file__).resolve().parents[1] / "_native" / "deploy" / "package-lock.json"
_PACKAGE = "node_modules/@earendil-works/pi-coding-agent"


def pinned_pi_version() -> str:
    """The exact Pi version the Pi Podman image is built from."""
    lock = json.loads(_LOCK.read_text(encoding="utf-8"))
    return lock["packages"][_PACKAGE]["version"]


def pi_cli_version(executable: str, *, timeout: float = 30) -> str:
    """Run ``pi --version`` and return the semantic version it reports."""
    try:
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Cannot run {executable} --version") from exc
    match = re.search(r"\b(\d+\.\d+\.\d+)\b", result.stdout)
    if match is None:
        raise ValueError(f"{executable} --version reported no version")
    return match.group(1)


def require_pinned_pi(executable: str) -> str:
    """Fail unless the host-process Pi is exactly the pinned version."""
    pinned, actual = pinned_pi_version(), pi_cli_version(executable)
    if actual != pinned:
        raise ValueError(
            f"Pi at {executable} is {actual}, but Diana pins Pi {pinned} (the Pi "
            f"Podman image's version); install it with `npm ci` from "
            f"{_LOCK.parent} (package.json and package-lock.json) and set pi_bin "
            "to its node_modules/.bin/pi"
        )
    return actual
