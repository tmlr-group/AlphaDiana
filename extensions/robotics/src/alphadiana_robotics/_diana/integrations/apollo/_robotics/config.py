"""Configuration and attempt validation for Apollo robotics adapters."""

from __future__ import annotations

import importlib
import math
import os
import re
from pathlib import Path

from ..robotics_gate import MIN_AGENT_DEADLINE_S
from ..robotics_slots import parse_gpu_slots

# Diana's process deadline is only a backstop: Apollo's own 6000 s agent
# episode clock decides budget exhaustion, and Diana adds startup/teardown room.
DEFAULT_TIMEOUT_S = {"agent": MIN_AGENT_DEADLINE_S, "direct": 3600}
# Planner-free drivers (direct, replay) need no planner start-up room.
DEFAULT_PLANNER_FREE_TIMEOUT_S = 3600
# rd-sim tears its container down for up to ~20 s after SIGTERM; give the
# worker this long before its process group is killed.
TERMINATE_GRACE_S = 30

_REQUIRED_OPTIONS = {"python_executable", "config_paths"}
_OPTIONAL_OPTIONS = {
    "timeout",
    "gpu_slots",
    "reportable",
    "rd_setup_result",
    "attempt",
}
_ATTEMPT_ROLES = {"primary", "replacement"}


def _validate_attempt(value) -> dict:
    """A replacement attempt is a separate labelled run, never a silent redo."""
    if value is None:
        return {"role": "primary"}
    if not isinstance(value, dict) or value.get("role") not in _ATTEMPT_ROLES:
        raise ValueError("attempt.role must be 'primary' or 'replacement'")
    if value["role"] == "primary":
        if set(value) != {"role"}:
            raise ValueError("A primary attempt takes no other attempt fields")
        return {"role": "primary"}
    if set(value) != {"role", "replaces_run_id", "reason"} or not all(
        isinstance(value[key], str) and value[key]
        for key in ("replaces_run_id", "reason")
    ):
        raise ValueError("A replacement attempt requires replaces_run_id and reason")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value["replaces_run_id"]):
        raise ValueError("attempt.replaces_run_id must be a Diana run ID")
    return dict(value)


def validate_config(config: dict, *, allow_unbounded: bool = False) -> None:
    try:
        importlib.import_module("psutil")
    except ImportError as exc:
        raise ValueError("apollo_robotics requires alphadiana[native-process]") from exc
    if (
        not isinstance(config, dict)
        or not _REQUIRED_OPTIONS <= set(config)
        or not set(config) <= _REQUIRED_OPTIONS | _OPTIONAL_OPTIONS
    ):
        raise ValueError(
            "apollo_robotics requires python_executable and config_paths; optional "
            f"{sorted(_OPTIONAL_OPTIONS)}"
        )
    if "gpu_slots" in config:
        parse_gpu_slots(config["gpu_slots"])
    if type(config.get("reportable", False)) is not bool:
        raise ValueError("reportable must be a boolean")
    if "rd_setup_result" in config and (
        not isinstance(config["rd_setup_result"], str)
        or not Path(config["rd_setup_result"]).is_absolute()
    ):
        raise ValueError("rd_setup_result must be an absolute path")
    _validate_attempt(config.get("attempt"))
    executable = config["python_executable"]
    if (
        not isinstance(executable, str)
        or not Path(executable).is_absolute()
        or not Path(executable).is_file()
        or not os.access(executable, os.X_OK)
    ):
        raise ValueError("python_executable must be an absolute installed interpreter")
    timeout = config.get("timeout", DEFAULT_TIMEOUT_S["agent"])
    if not (allow_unbounded and timeout is None) and (
        type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0
    ):
        raise ValueError("timeout must be a positive finite episode deadline")
    paths = config["config_paths"]
    if not isinstance(paths, dict) or not paths:
        raise ValueError("config_paths must map Diana task IDs to Apollo recipe paths")
    for key, path in paths.items():
        if (
            not isinstance(key, str)
            or not key
            or not isinstance(path, str)
            or not Path(path).is_absolute()
            or not Path(path).is_file()
        ):
            raise ValueError(
                "config_paths requires task IDs and existing absolute recipe paths"
            )


def validate_experiment_config(agent_cls, config) -> list[str]:
    """Validate run-level Diana experiment configuration for an Apollo robotics agent."""
    errors = []
    if config.benchmark_name not in agent_cls.benchmarks:
        errors.append(
            f"{agent_cls.name} supports {', '.join(sorted(agent_cls.benchmarks))}"
        )
    if config.benchmark_name == "robocasa":
        episodes = config.benchmark_config.get("episodes", 1)
        if type(episodes) is not int or episodes != 1:
            errors.append(
                "apollo_robotics requires one fresh RoboCasa episode per task"
            )
    if config.scorer_name != agent_cls.paired_scorer:
        errors.append(f"{agent_cls.name} requires scorer '{agent_cls.paired_scorer}'")
    if config.strict_isolation:
        errors.append("apollo_robotics process ownership is not a filesystem sandbox")
    # One sample per case, no in-run retry and no in-place redo: a
    # replacement attempt must be a new, labelled run (see ``attempt``).
    for name, expected in (
        ("num_samples", 1),
        ("task_retries", 0),
        ("redo_all", True),
    ):
        if getattr(config, name) != expected:
            errors.append(f"apollo_robotics requires {name}={expected}")
    options = config.agent_config if isinstance(config.agent_config, dict) else {}
    slots = options.get("gpu_slots")
    if slots is None:
        if config.max_concurrent != 1:
            errors.append(
                "apollo_robotics requires max_concurrent=1 unless gpu_slots "
                "assigns each concurrent episode its own GPU slot"
            )
    else:
        if config.benchmark_name != "robodojo":
            errors.append("apollo_robotics gpu_slots apply only to RoboDojo")
        try:
            count = len(parse_gpu_slots(slots)[0])
        except ValueError:
            count = None  # validate_config reports the detail below
        if count is not None and not 1 <= config.max_concurrent <= count:
            errors.append(
                f"apollo_robotics max_concurrent must be between 1 and the "
                f"{count} configured GPU slots"
            )
    if options.get("reportable") is True and config.benchmark_name != "robodojo":
        errors.append("apollo_robotics reportable runs are RoboDojo-only")
    attempt = options.get("attempt")
    if (
        isinstance(attempt, dict)
        and attempt.get("replaces_run_id") is not None
        and attempt.get("replaces_run_id") == getattr(config, "run_id", None)
    ):
        errors.append("A replacement run must use a new run_id")
    try:
        validate_config(config.agent_config, allow_unbounded=True)
    except (TypeError, ValueError, OSError) as exc:
        errors.append(str(exc))
    return errors
