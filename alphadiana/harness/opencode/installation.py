"""OpenCode package preparation shared by task and controller runtimes.

Callers own the execution transport and its lifetime. This module owns the
package recipe, version check, and install-versus-preinstalled decision.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from alphadiana.harness.sandboxes.base import ExecutionResult

NODE_RUNTIME_ROOT = "/tmp/openclaw-node"
NODE_RUNTIME_BIN = f"{NODE_RUNTIME_ROOT}/bin"
NODE_TARBALL = "node-v22.18.0-linux-x64.tar.xz"
NODE_DOWNLOAD_URL = f"https://npmmirror.com/mirrors/node/v22.18.0/{NODE_TARBALL}"
NODE_SHA256 = "c1bfeecf1d7404fa74728f9db72e697decbd8119ccc6f5a294d795756dfcfca7"
NPM_REGISTRY = "https://registry.npmmirror.com"
OPENCODE_VERSION = "latest"
DEFAULT_CONTROLLER_IMAGE = "alphadiana-opencode-podman:latest"
_IMPLEMENTATION_DIGEST = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def with_node_path(command: str) -> str:
    return (
        f'if [ -d {NODE_RUNTIME_BIN} ]; then export PATH="{NODE_RUNTIME_BIN}:$PATH"; fi\n'
        + command
    )


def install_command(version: str = "") -> str:
    """Use an existing supported Node, or bootstrap the checksum-bound Node."""
    package = shlex.quote(f"opencode-ai@{version or OPENCODE_VERSION}")
    return "\n".join(
        [
            "set -e",
            "if ! command -v node >/dev/null 2>&1 || ! node -e \"process.exit(Number(process.versions.node.split('.')[0]) >= 20 ? 0 : 1)\" || ! command -v npm >/dev/null 2>&1 || ! npm --version >/dev/null 2>&1; then",
            "  if ! command -v wget >/dev/null 2>&1 || ! command -v xz >/dev/null 2>&1; then",
            "    apt-get update -qq",
            "    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wget ca-certificates xz-utils",
            "    rm -rf /var/lib/apt/lists/*",
            "  fi",
            with_node_path("true"),
            f"  rm -rf {NODE_RUNTIME_ROOT} /tmp/{NODE_TARBALL}",
            f"  wget -q -O /tmp/{NODE_TARBALL} {NODE_DOWNLOAD_URL}",
            f'  echo "{NODE_SHA256}  /tmp/{NODE_TARBALL}" | sha256sum -c -',
            f"  tar -xf /tmp/{NODE_TARBALL} -C /tmp",
            f"  mv /tmp/node-v22.18.0-linux-x64 {NODE_RUNTIME_ROOT}",
            f"  rm -f /tmp/{NODE_TARBALL}",
            "fi",
            with_node_path("true"),
            f"npm config set registry {NPM_REGISTRY}",
            # The wrapper requires its platform-specific optional dependency.
            f"npm install -g {package}",
            "npm cache clean --force || true",
        ]
    )


DEFAULT_INSTALL_OPENCODE_COMMAND = install_command()


@dataclass(frozen=True)
class OpenCodeInstallation:
    version: str
    command: str | None

    @classmethod
    def from_config(cls, config: Mapping) -> OpenCodeInstallation:
        version = str(config.get("opencode_version", "") or "").strip()
        command = config.get("install_opencode_command", install_command(version))
        if command is not None and not isinstance(command, str):
            raise ValueError("install_opencode_command must be a string or null")
        return cls(version, command)

    def require_pin(self) -> None:
        if not re.fullmatch(
            r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?", self.version
        ):
            raise ValueError(
                "opencode_version must be an exact package version for preparation"
            )

    @property
    def digest(self) -> str:
        content = json.dumps(
            {
                "version": self.version,
                "command": self.command,
                "implementation": _IMPLEMENTATION_DIGEST,
                "version_probe": with_node_path("opencode --version"),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return "sha256:" + hashlib.sha256(content).hexdigest()

    def ensure(
        self,
        execute: Callable[[str], ExecutionResult],
        *,
        allow_install: bool = True,
        replace: bool = False,
    ) -> dict:
        check = execute(
            with_node_path("command -v opencode >/dev/null 2>&1 && opencode --version")
        )
        actual = self._normalize_version(check.stdout) if check.exit_code == 0 else ""
        if actual and (not self.version or actual == self.version):
            return self._receipt(actual, installed=False)
        if actual and not replace:
            raise RuntimeError(f"Expected OpenCode {self.version}, found {actual}")
        if not allow_install or not self.command:
            raise RuntimeError(
                "OpenCode executable is missing or unreadable in the preinstalled runtime"
            )
        result = execute(with_node_path(self.command))
        if result.exit_code != 0:
            raise RuntimeError(f"Failed to install OpenCode (exit {result.exit_code})")
        check = execute(with_node_path("opencode --version"))
        actual = self._normalize_version(check.stdout)
        if (
            check.exit_code != 0
            or not actual
            or (self.version and actual != self.version)
        ):
            raise RuntimeError("Installed OpenCode does not match opencode_version")
        return self._receipt(actual, installed=True)

    @staticmethod
    def _normalize_version(output: str) -> str:
        value = output.strip().splitlines()[0].strip() if output.strip() else ""
        return value.removeprefix("opencode ").removeprefix("v")

    def _receipt(self, actual: str, *, installed: bool) -> dict:
        return {
            "requested_version": self.version or None,
            "actual_version": actual,
            "requested_installer_digest": self.digest,
            "installed": installed,
        }
