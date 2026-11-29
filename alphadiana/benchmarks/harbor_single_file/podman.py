"""Execute one SkyDiscover Harbor-format verdict in a fresh Podman container."""

from __future__ import annotations

import json
import logging
import math
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

_REWARD_LIMIT = 65536
_REWARD_ROOT = "/logs/verifier"
_LOGGER = logging.getLogger(__name__)


class SkyHarborEvaluationError(RuntimeError):
    """No attributable Harbor reward is available for this attempt."""

    error_type = "verifier_error"


@dataclass(frozen=True)
class HarborOutcome:
    reward: float
    metrics: dict[str, float]
    reward_file: str
    test_exit_code: int


def _podman(
    stage: str, *args: str, input: str | None = None, timeout: float = 30
) -> str:
    try:
        result = subprocess.run(
            ["podman", *args],
            input=input,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise SkyHarborEvaluationError(
            f"Harbor {stage} exceeded {timeout:g} seconds"
        ) from error
    except subprocess.CalledProcessError as error:
        raise SkyHarborEvaluationError(
            f"Harbor {stage} failed with exit {error.returncode}"
        ) from error
    except OSError as error:
        raise SkyHarborEvaluationError(
            f"Harbor {stage} could not start Podman"
        ) from error
    return result.stdout


def inspect_image(image_id: str) -> None:
    actual = _podman(
        "image inspection", "image", "inspect", "--format", "{{.Id}}", image_id
    ).strip()
    if actual.removeprefix("sha256:") != image_id.removeprefix("sha256:"):
        raise SkyHarborEvaluationError(
            "Harbor image ID does not match the configured image"
        )


def _verify_no_mounts(container: str) -> None:
    raw = _podman(
        "mount inspection",
        "container",
        "inspect",
        "--format",
        "{{json .Mounts}}",
        container,
    )
    try:
        mounts = json.loads(raw)
    except ValueError as error:
        raise SkyHarborEvaluationError(
            "Harbor container mounts could not be verified"
        ) from error
    if mounts not in (None, []):
        raise SkyHarborEvaluationError("Harbor container has an unexpected mount")


def _numeric(value) -> float:
    if type(value) not in {int, float, str}:
        raise ValueError("Expected a numeric Harbor reward")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Expected a finite Harbor reward")
    return result


def _read_reward(container: str, exit_code: int) -> HarborOutcome:
    # The original evaluator prefers JSON and can fall back to a valid text reward.
    for name in ("reward.json", "reward.txt"):
        content = _podman(
            "reward collection",
            "exec",
            container,
            "/bin/sh",
            "-c",
            'if [ -f "$1" ] && [ ! -L "$1" ]; then head -c "$2" "$1"; fi',
            "read-reward",
            f"{_REWARD_ROOT}/{name}",
            str(_REWARD_LIMIT + 1),
        )
        if not content.strip() or len(content.encode()) > _REWARD_LIMIT:
            continue
        try:
            if name.endswith(".txt"):
                return HarborOutcome(_numeric(content.strip()), {}, name, exit_code)
            data = json.loads(content)
            if not isinstance(data, dict):
                continue
            reward = _numeric(data.get("reward", data.get("score")))
            metrics = {
                key: float(value)
                for key, value in data.items()
                if key not in {"reward", "score", "combined_score"}
                and type(value) in {int, float}
                and math.isfinite(value)
            }
            return HarborOutcome(reward, metrics, name, exit_code)
        except (ValueError, OverflowError):
            continue
    raise SkyHarborEvaluationError(
        f"Harbor test exited {exit_code} without a finite reward file"
    )


def evaluate(
    root: Path, image_id: str, destination: str, source: str, timeout: float
) -> HarborOutcome:
    if len(source.encode()) > 1024**2:
        raise SkyHarborEvaluationError("Harbor submission exceeds one MiB")
    container = "diana-sky-harbor-" + uuid.uuid4().hex
    try:
        _podman(
            "container startup",
            "run",
            "--detach",
            "--rm",
            "--name",
            container,
            "--pull=never",
            "--network=none",
            "--http-proxy=false",
            "--image-volume=ignore",
            "--default-mounts-file=/dev/null",
            "--security-opt=no-new-privileges",
            "--cap-drop=all",
            "--pids-limit=256",
            "--entrypoint",
            "sleep",
            image_id,
            "infinity",
        )
        _verify_no_mounts(container)
        _podman(
            "verifier setup",
            "exec",
            container,
            "/bin/sh",
            "-ec",
            "rm -rf /tests; mkdir -p /logs/verifier /logs/agent /logs/artifacts; "
            "rm -f /logs/verifier/reward.txt /logs/verifier/reward.json",
        )
        _podman("test upload", "cp", str(root / "tests"), container + ":/tests")
        _podman(
            "source upload",
            "exec",
            "-i",
            container,
            "/bin/sh",
            "-ec",
            'mkdir -p "${1%/*}"; cat > "$1"',
            "write-source",
            destination,
            input=source,
        )
        # The test may exit nonzero and still write a valid official reward.
        status = _podman(
            "test execution",
            "exec",
            container,
            "/bin/sh",
            "-ec",
            "chmod +x /tests/test.sh; code=0; /tests/test.sh </dev/null >/dev/null 2>&1 || code=$?; "
            'printf "%s\\n" "$code"',
            timeout=timeout,
        ).strip()
        if not status.isascii() or not status.isdecimal() or int(status) > 255:
            raise SkyHarborEvaluationError(
                "Harbor test did not return a valid exit status"
            )
        return _read_reward(container, int(status))
    finally:
        # A failed or timed-out creation may have started the exact named container.
        evaluation_failed = sys.exc_info()[0] is not None
        try:
            _podman("container cleanup", "rm", "--force", "--ignore", container)
        except SkyHarborEvaluationError:
            if not evaluation_failed:
                raise
            _LOGGER.warning("Harbor cleanup failed for %s", container, exc_info=True)
