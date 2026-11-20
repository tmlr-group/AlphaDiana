"""Refuse a reportable RoboDojo run unless its execution conditions are proven.

A reportable run must start inside the verified rd-sim environment on a host
whose ``rd-setup`` verdict is ``usable``, with Apollo recipes that keep the
6000 s agent episode clock and one environment per worker, from clean code.
The resulting provenance is attached to every record of the run.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
from pathlib import Path

AGENT_EPISODE_CLOCK_S = 6000
# Diana's deadline starts before Apollo's worker start-up and must cover
# start-up and teardown too, or time-exhausted failures turn infra-invalid.
MIN_AGENT_DEADLINE_S = 7800
_SHA256 = re.compile(r"[0-9a-f]{64}")


def default_setup_result() -> Path:
    return Path.home() / ".local/share/rd-sim/user/verify/setup-result.json"


def _read_json(path: Path, what: str) -> tuple[dict, str]:
    try:
        data = path.read_bytes()
        value = json.loads(data)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read the {what} {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"The {what} {path} must be a JSON object")
    return value, hashlib.sha256(data).hexdigest()


def check_setup_result(path) -> dict:
    """The host's last rd-setup verdict must be ``usable``."""
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("rd_setup_result must be an absolute path")
    result, digest = _read_json(path, "rd-setup result")
    if result.get("verdict") != "usable":
        raise ValueError(
            f"rd-setup verdict is {result.get('verdict')!r}, not 'usable'; "
            "rerun rd-setup on this host before a reportable run"
        )
    return {
        "path": str(path),
        "sha256": digest,
        "verdict": "usable",
        **{
            key: result.get(key)
            for key in (
                "release",
                "when",
                "gpu_model",
                "driver",
                "render_class",
                "gpus",
            )
        },
    }


def check_rdsim_launch(environ) -> dict:
    """Workers must start through Apollo's rd-sim launcher with one env each."""
    value = environ.get("RDSIM_LAUNCH_CONFIG")
    if not value or not Path(value).is_absolute():
        raise ValueError(
            "A reportable RoboDojo run requires RDSIM_LAUNCH_CONFIG (rd-sim launch mode)"
        )
    config, digest = _read_json(Path(value), "rd-sim launch config")
    if config.get("num_envs", 1) != 1 or type(config.get("num_envs", 1)) is not int:
        raise ValueError("The rd-sim launch config must keep num_envs=1")
    if not isinstance(config.get("image_sha256"), str) or not _SHA256.fullmatch(
        config["image_sha256"]
    ):
        raise ValueError("The rd-sim launch config must pin image_sha256")
    for key in ("rd_sim", "robodojo_revision"):
        if not isinstance(config.get(key), str) or not config[key]:
            raise ValueError(f"The rd-sim launch config must set {key}")
    return {
        "path": value,
        "sha256": digest,
        "image_sha256": config["image_sha256"],
        "robodojo_revision": config["robodojo_revision"],
    }


def check_recipe_summary(summary: dict, *, driver: str, concurrent: bool) -> None:
    """Validate one recipe as Apollo resolved it in the episode interpreter."""
    if summary.get("benchmark") != "robodojo" or summary.get("backend") != "robodojo":
        raise ValueError("A reportable run requires a RoboDojo recipe and backend")
    if summary.get("rdsim_launcher") is not True:
        raise ValueError(
            "Recipe worker_command must start the worker through rdsim_launch.py"
        )
    if summary.get("driver") != driver:
        raise ValueError(f"Recipe driver must be {driver!r}")
    if summary.get("execution_concurrency") != 1 or summary.get("resume") is not False:
        raise ValueError("Recipe must run one fresh episode per worker")
    if driver == "agent" and summary.get("episode_timeout_s") != AGENT_EPISODE_CLOCK_S:
        raise ValueError(
            f"Agent recipe episode_timeout_s must be {AGENT_EPISODE_CLOCK_S} "
            f"(found {summary.get('episode_timeout_s')!r})"
        )
    if concurrent and summary.get("policy_lifecycle") != "external":
        raise ValueError(
            "Concurrent episodes require the shared external VLA service "
            "(deployment.options.lifecycle: external)"
        )


def check_code(identities: dict) -> dict:
    """Every Git checkout that runs must be clean; installed wheels keep a version."""
    for name, entry in identities.items():
        if entry is None:
            raise ValueError(f"{name} is not importable by the episode interpreter")
        if "commit" in entry and entry.get("dirty") is not False:
            raise ValueError(
                f"{name} checkout {entry['path']} has uncommitted changes; "
                "commit them before a reportable run"
            )
        if "commit" not in entry and not entry.get("version"):
            raise ValueError(f"{name} has neither a Git commit nor a package version")
    return identities


def recipe_check(python_executable: str, config_paths: dict) -> dict:
    """Resolve recipes and code identity in the interpreter that runs episodes."""
    worker = Path(__file__).with_name("robotics_worker.py")
    completed = subprocess.run(
        [
            python_executable,
            "-I",
            str(worker),
            "--check",
            json.dumps(sorted(set(config_paths.values()))),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if completed.returncode != 0:
        raise ValueError(
            f"Apollo recipe check failed: {completed.stderr.strip()[-2000:]}"
        )
    return json.loads(completed.stdout)


def reportable_provenance(config: dict, *, driver: str, concurrent: bool) -> dict:
    """Run every gate check; return the run-level provenance or raise."""
    from .robotics_worker import code_identity

    if driver == "agent" and not (
        type(config["timeout"]) in (int, float)
        and config["timeout"] >= MIN_AGENT_DEADLINE_S
    ):
        raise ValueError(
            f"A reportable agent run needs a Diana timeout of at least "
            f"{MIN_AGENT_DEADLINE_S} s: the {AGENT_EPISODE_CLOCK_S} s Apollo episode "
            "clock plus worker start-up and teardown"
        )
    setup = check_setup_result(config.get("rd_setup_result") or default_setup_result())
    launch = check_rdsim_launch(os.environ)
    checked = recipe_check(config["python_executable"], config["config_paths"])
    for path, summary in checked["recipes"].items():
        try:
            check_recipe_summary(summary, driver=driver, concurrent=concurrent)
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    code = check_code({**checked["code"], **code_identity(("alphadiana",))})
    return {
        "reportable": True,
        "hostname": socket.gethostname(),
        "host_class": setup.get("render_class"),
        "rd_setup": setup,
        "rdsim_launch": launch,
        "code": code,
        "recipes": {
            path: {
                key: summary.get(key)
                for key in ("sha256", "composed_sha256", "runtimes", "policy_lifecycle")
            }
            for path, summary in checked["recipes"].items()
        },
    }
