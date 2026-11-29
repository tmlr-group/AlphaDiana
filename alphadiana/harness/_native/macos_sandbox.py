"""Explicit read allowlist for native generation, applied before plugin startup.

Configuration is trusted experiment policy, never candidate-controlled. Runtime
roots must contain software only: allowing a dataset under one admits its bytes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def validate_settings(config):
    settings = config.get("macos_sandbox")
    if "macos_sandbox" not in config:
        return
    if sys.platform != "darwin" or config.get("runtime") != "process":
        raise ValueError("macos_sandbox requires native macOS process execution")
    if not isinstance(settings, dict) or set(settings) != {"read_roots"}:
        raise ValueError("macos_sandbox requires exactly read_roots")
    roots = settings["read_roots"]
    if not isinstance(roots, list) or not roots:
        raise ValueError("macos_sandbox read_roots must be a nonempty list")
    for value in roots:
        if not isinstance(value, str):
            raise ValueError(
                "macos_sandbox read_roots must contain absolute directories"
            )
        path = Path(value)
        if not path.is_absolute() or not path.is_dir() or str(path.resolve()) != value:
            raise ValueError(
                "macos_sandbox read_roots must be canonical existing directories"
            )
        if path in {
            Path("/"),
            Path.home(),
            Path("/Users"),
            Path("/private"),
            Path("/private/tmp"),
            Path("/tmp"),
        }:
            raise ValueError(
                "macos_sandbox read_roots cannot grant broad host directories"
            )
    endpoint = urlsplit(config.get("api_base", ""))
    if (
        endpoint.scheme != "http"
        or endpoint.hostname != "127.0.0.1"
        or endpoint.username
        or endpoint.password
        or endpoint.port is None
        or endpoint.port == 0
    ):
        raise ValueError("macos_sandbox requires an explicit HTTP 127.0.0.1 model port")
    training = config.get("training")
    if training is not None and (
        not isinstance(training, dict) or training.get("enabled", True)
    ):
        raise ValueError("macos_sandbox does not admit training capture proxies")
    if "tool_session" in config:
        raise ValueError("macos_sandbox does not admit external MCP services")


def profile(config, root, candidate=None):
    """Produce the immutable per-invocation profile for the owned wrapper."""
    validate_settings(config)
    if "macos_sandbox" not in config:
        return None
    roots = [Path(p) for p in config["macos_sandbox"]["read_roots"]]
    roots += [
        Path(root).resolve(),
        Path("/System/Library"),
        Path("/usr/lib"),
        Path("/usr/share"),
        Path("/bin"),
        Path("/usr/bin"),
    ]
    if candidate:
        roots.append(Path(candidate).resolve())
    ancestors = {p for root in roots for p in root.parents}

    def quote(value):
        return json.dumps(str(value), ensure_ascii=False)

    subpaths = " ".join(f"(subpath {quote(p)})" for p in roots)
    literals = " ".join(f"(literal {quote(p)})" for p in sorted(ancestors))
    work = Path(root).resolve()
    port = urlsplit(config["api_base"]).port
    return "\n".join(
        [
            "(version 1)",
            "(deny default)",
            "(allow process-fork)",
            f"(allow process-exec {subpaths})",
            "(allow process-info* (target self))",
            "(allow signal (target self) (target children))",
            "(allow sysctl-read)",
            '(allow file-read-data (literal "/"))',
            f"(allow file-read-metadata {literals})",
            f'(allow file-read* {subpaths} (literal "/dev/null") (literal "/dev/random") (literal "/dev/urandom"))',
            f'(allow file-write* (subpath {quote(work / "home")}) (subpath {quote(work / "work")}) (literal "/dev/null"))',
            # A link to disallowed data must not turn an allowed scratch path into a read grant.
            "(deny file-link file-clone)",
            f'(allow network-outbound (remote tcp "localhost:{port}"))',
        ]
    )
