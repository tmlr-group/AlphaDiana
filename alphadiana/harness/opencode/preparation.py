"""Explicit, leased preparation of immutable OpenCode controller images.

Only software inputs enter the preparation container. Task workspaces, model
settings, credentials and memory are injected later by each execution owner.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import signal
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from alphacore.execution.container_runtime.podman_cli import PodmanCLI, PodmanError
from alphacore.execution.container_runtime.proxy_env import podman_proxy_env
from alphacore.storage import FileLease, LeaseBusyError, atomic_json, read_bytes

from alphadiana.harness.environments.base import ExecutionResult
from alphadiana.harness.opencode.installation import (
    DEFAULT_CONTROLLER_IMAGE,
    OpenCodeInstallation,
    with_node_path,
)

_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_RECIPE_FIELDS = (
    "base_image",
    "package",
    "requested_version",
    "installer_digest",
    "preparer_digest",
    "platform",
    "user",
)
_IMPLEMENTATION_DIGEST = (
    "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
)


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def image_identity(
    runtime: PodmanCLI, image: str, *, timeout: float | None = None
) -> dict:
    """Resolve labels once; execution and receipts use the immutable ID."""
    data = json.loads(runtime.inspect(image, timeout=timeout).stdout)
    if not isinstance(data, list) or len(data) != 1:
        raise ValueError("Expected one controller image")
    info = data[0]
    identity = info.get("Id", info.get("ID", ""))
    if isinstance(identity, str) and re.fullmatch(r"[0-9a-f]{64}", identity):
        identity = "sha256:" + identity
    if not isinstance(identity, str) or not _DIGEST.fullmatch(identity):
        raise ValueError("Controller image has no immutable sha256 ID")
    return {
        "image": identity,
        "platform": {
            "os": info["Os"],
            "architecture": info["Architecture"],
            "variant": info.get("Variant", ""),
        },
        "user": str(info.get("Config", {}).get("User") or "0"),
    }


def validate_prepared_runtime(receipt: object, *, version: str = "") -> dict:
    """Validate a portable receipt without allocating or inspecting a container."""
    if (
        not isinstance(receipt, dict)
        or type(receipt.get("schema_version")) is not int
        or receipt["schema_version"] != 1
    ):
        raise ValueError(
            "prepared_runtime requires a schema_version=1 preparation receipt"
        )
    for key in (
        "image",
        "base_image",
        "installer_digest",
        "preparer_digest",
        "recipe_id",
    ):
        if not isinstance(receipt.get(key), str) or not _DIGEST.fullmatch(receipt[key]):
            raise ValueError(
                f"prepared_runtime.{key} must be an immutable sha256 identity"
            )
    if receipt.get("package") != "opencode-ai":
        raise ValueError("prepared_runtime must provide opencode-ai")
    expected = receipt.get("requested_version")
    if not isinstance(expected, str) or not expected:
        raise ValueError("prepared_runtime.requested_version is required")
    if receipt.get("actual_version") != expected or (version and version != expected):
        raise ValueError("prepared_runtime does not match opencode_version")
    OpenCodeInstallation(expected, None).require_pin()
    if not isinstance(receipt.get("platform"), dict) or not isinstance(
        receipt.get("user"), str
    ):
        raise ValueError("prepared_runtime must record platform and runtime user")
    if receipt["recipe_id"] != _digest({key: receipt[key] for key in _RECIPE_FIELDS}):
        raise ValueError("prepared_runtime recipe identity differs from its inputs")
    if (
        type(receipt.get("installed")) is not bool
        or type(receipt.get("reused")) is not bool
    ):
        raise ValueError("prepared_runtime installed and reused flags must be booleans")
    duration = receipt.get("preparation_seconds")
    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or not math.isfinite(duration)
        or duration < 0
    ):
        raise ValueError("prepared_runtime must record a finite preparation duration")
    inventory = receipt.get("dependency_inventory_sha256")
    if inventory is not None and (
        not isinstance(inventory, str) or not _DIGEST.fullmatch(inventory)
    ):
        raise ValueError("prepared_runtime dependency inventory digest is invalid")
    # Round-trip rejects non-JSON values and detaches nested caller mutations.
    return json.loads(json.dumps(receipt, allow_nan=False))


@contextmanager
def _cleanup_on_termination():
    # Respect an embedding application's existing signal owner. Standalone
    # Python/CLI callers translate normal termination into owned cleanup.
    handler = None
    if (
        threading.current_thread() is threading.main_thread()
        and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
    ):

        def terminate(signum, frame):
            raise SystemExit(128 + signum)

        handler = terminate
        signal.signal(signal.SIGTERM, handler)
    try:
        yield
    finally:
        if handler is not None and signal.getsignal(signal.SIGTERM) is handler:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)


def prepare_opencode(
    config: dict,
    *,
    cache_dir: str | Path,
    timeout: float = 600,
    runtime: PodmanCLI | None = None,
) -> dict:
    """Prepare or reuse software with scoped termination cleanup."""
    from alphadiana.harness.opencode import validate_config

    validate_config({"controller_mode": "podman", **config})
    with _cleanup_on_termination():
        return _prepare_opencode(
            config, cache_dir=cache_dir, timeout=timeout, runtime=runtime
        )


def _prepare_opencode(
    config: dict,
    *,
    cache_dir: str | Path,
    timeout: float = 600,
    runtime: PodmanCLI | None = None,
) -> dict:
    """Prepare or reuse software without starting a solver or reading task inputs."""
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("preparation timeout must be positive and finite")
    if config.get("runtime") or config.get("controller_mode", "podman") != "podman":
        raise ValueError("Explicit preparation requires the OpenCode Podman controller")
    if "prepared_runtime" in config:
        raise ValueError(
            "Prepare from controller_image, not an existing prepared_runtime receipt"
        )
    installation = OpenCodeInstallation.from_config(config)
    installation.require_pin()
    deadline = time.monotonic() + timeout
    runtime = runtime or PodmanCLI(default_timeout=timeout)
    if not callable(getattr(runtime, "remove_image", None)):
        raise RuntimeError(
            "OpenCode preparation requires Core Podman image cleanup support"
        )
    base = image_identity(
        runtime,
        str(config.get("controller_image") or DEFAULT_CONTROLLER_IMAGE),
        timeout=timeout,
    )
    if base["platform"]["os"] != "linux":
        raise ValueError("OpenCode preparation supports Linux images")
    if (
        base["platform"]["architecture"] != "amd64"
        and "install_opencode_command" not in config
    ):
        raise ValueError(
            "The standard Node bootstrap supports amd64; provide a platform-specific installer"
        )
    recipe = {
        "base_image": base["image"],
        "package": "opencode-ai",
        "requested_version": installation.version,
        "installer_digest": installation.digest,
        "preparer_digest": _IMPLEMENTATION_DIGEST,
        "platform": base["platform"],
        "user": base["user"],
    }
    recipe_id = _digest(recipe)
    directory = Path(cache_dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    stem = recipe_id.removeprefix("sha256:")
    receipt_path = directory / f"{stem}.json"
    while True:
        try:
            lease = FileLease.acquire(directory / f"{stem}.lock")
            break
        except LeaseBusyError:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    "Timed out waiting for OpenCode preparation ownership"
                ) from None
            time.sleep(0.05)
    try:
        if receipt_path.exists():
            receipt = validate_prepared_runtime(
                json.loads(read_bytes(directory, receipt_path.name, limit=1024 * 1024)),
                version=installation.version,
            )
            if receipt["recipe_id"] != recipe_id:
                raise ValueError("Cached OpenCode preparation has a different recipe")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("OpenCode software preparation deadline exceeded")
            if runtime.image_exists(receipt["image"], timeout=remaining):
                return {**receipt, "reused": True}
        return _prepare(
            runtime, installation, recipe, recipe_id, receipt_path, deadline
        )
    finally:
        lease.close()


def _prepare(runtime, installation, recipe, recipe_id, receipt_path, deadline):
    started = time.monotonic()
    owner = uuid4().hex
    container_name = "alphadiana-opencode-prepare-" + owner
    image_reference = "localhost/alphadiana-opencode-prepared:" + owner
    container_id = ""
    commit_started = False
    receipt = None
    steps = []
    installer_env = podman_proxy_env(os.environ, host_alias="127.0.0.1")

    def remaining():
        value = deadline - time.monotonic()
        if value <= 0:
            raise TimeoutError("OpenCode software preparation deadline exceeded")
        return value

    def execute(command):
        before = time.monotonic()
        try:
            result = runtime.exec(
                container_id,
                ["/bin/sh", "-c", command],
                env=installer_env
                if installation.command
                and command == with_node_path(installation.command)
                else {},
                timeout=remaining(),
                check=False,
            )
        except PodmanError as error:
            # Proxy authentication belongs to the transient exec only. Do not
            # expose its argv or stderr through a preparation exception.
            raise RuntimeError(
                f"OpenCode preparation exec failed (exit {error.result.returncode})"
            ) from None
        duration = time.monotonic() - before
        # Structured setup logs exclude command text and provider/run inputs.
        steps.append(
            {
                "step": len(steps) + 1,
                "exit_code": result.returncode,
                "wall_time_seconds": duration,
            }
        )
        return ExecutionResult(
            result.returncode, result.stdout, result.stderr, duration
        )

    try:
        result = runtime.run(
            recipe["base_image"],
            name=container_name,
            detach=True,
            remove=True,
            user=recipe["user"],
            entrypoint="/bin/sh",
            # A caller killed without unwinding cannot leave an indefinite
            # container. Its own lifetime remains bounded by the same budget.
            command=["-c", "sleep " + str(max(1, math.ceil(remaining())))],
            env={"HOME": "/tmp/alphadiana-prepare-home"},
            workdir="/",
            network="host",
            extra_args=[
                "--http-proxy=false",
                "--label",
                "alphadiana.component=opencode-preparation",
                "--label",
                f"alphadiana.recipe={recipe_id}",
                "--label",
                f"alphadiana.preparation={owner}",
            ],
            timeout=remaining(),
        )
        container_id = result.stdout.strip()
        if not container_id:
            raise RuntimeError("Podman did not return a preparation container ID")
        installed = installation.ensure(execute, replace=True)
        inventory = execute(
            with_node_path(
                "npm ls -g --all --json > /opt/alphadiana-opencode-packages.json && cat /opt/alphadiana-opencode-packages.json"
            )
        )
        inventory_digest = None
        if inventory.exit_code == 0:
            json.loads(inventory.stdout)
            inventory_digest = (
                "sha256:" + hashlib.sha256(inventory.stdout.encode()).hexdigest()
            )
        installation.ensure(execute, allow_install=False)
        # Even --version can create XDG caches; remove the private HOME last.
        runtime.exec(
            container_id,
            ["rm", "-rf", "/tmp/alphadiana-prepare-home"],
            timeout=remaining(),
        )
        commit_timeout = remaining()
        commit_started = True
        image = runtime.commit(
            container_id, reference=image_reference, timeout=commit_timeout
        ).stdout.strip()
        resolved = image_identity(runtime, image, timeout=remaining())
        if (
            resolved["platform"] != recipe["platform"]
            or resolved["user"] != recipe["user"]
        ):
            raise RuntimeError("Prepared image changed its platform or runtime user")
        receipt = {
            "schema_version": 1,
            **recipe,
            "recipe_id": recipe_id,
            "image": resolved["image"],
            "actual_version": installed["actual_version"],
            "installed": installed["installed"],
            "dependency_inventory_sha256": inventory_digest,
            "preparation_seconds": time.monotonic() - started,
            "reused": False,
            "preparation_steps": steps,
        }
        validate_prepared_runtime(receipt, version=installation.version)
        atomic_json(receipt_path, receipt)
        return receipt
    finally:
        try:
            # Retain the exact owned name even if startup never returns an ID.
            runtime.rm(
                container_id or container_name,
                force=True,
                ignore_missing=True,
                volumes=True,
                timeout=30,
                check=True,
            )
        finally:
            if commit_started:
                # atomic_json can replace successfully then report a durability
                # error. A visible receipt must never point at a removed image.
                published = False
                if receipt is not None and receipt_path.exists():
                    saved = json.loads(
                        read_bytes(
                            receipt_path.parent, receipt_path.name, limit=1024 * 1024
                        )
                    )
                    published = saved == receipt
                if not published and runtime.image_exists(image_reference, timeout=30):
                    runtime.remove_image(image_reference, timeout=30)
