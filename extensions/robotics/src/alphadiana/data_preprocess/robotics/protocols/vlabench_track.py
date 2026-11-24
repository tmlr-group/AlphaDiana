"""Validate pinned VLABench track data without executing its registry."""
from __future__ import annotations
import ast
import hashlib
import json
from pathlib import Path
from typing import Any
from alphacore.environments.robotics.protocol import RobotEvidenceError, RobotProtocolError
from alphacore.environments.robotics.sources import git_output
from .vlabench_contracts import REVISION, TRACK

def verify_checkout(checkout: Path) -> None:
    if git_output(checkout, "rev-parse", "HEAD") != REVISION:
        raise RobotEvidenceError("VLABench source revision does not match versions.json")
    if git_output(checkout, "status", "--porcelain", "--untracked-files=no"):
        raise RobotEvidenceError("VLABench source has tracked modifications")
    for line in git_output(checkout, "ls-files", "-v").splitlines():
        if line and (line[0] == "S" or line[0].islower()):
            raise RobotEvidenceError("VLABench source uses hidden Git index flags")
    for name in git_output(checkout, "ls-files", "--others", "--exclude-standard").splitlines():
        if Path(name).suffix.lower() in {".py", ".pyi", ".so", ".pyd", ".pth"}:
            raise RobotEvidenceError("VLABench source contains untracked executable files")


def read_track(checkout: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int], str]:
    """Read literal config data; never execute VLABench's Python registry."""
    configs = checkout / "VLABench/configs"
    content = (configs / "evaluation/tracks" / f"{TRACK}.json").read_bytes()
    track = json.loads(content)
    if (
        not isinstance(track, dict)
        or len(track) != 10
        or any(
            not isinstance(name, str)
            or not isinstance(episodes, list)
            or len(episodes) != 50
            or any(not isinstance(episode, dict) for episode in episodes)
            for name, episodes in track.items()
        )
    ):
        raise RobotProtocolError("VLABench track-1 requires ten tasks with fifty episode configs")
    registry = ast.parse((configs / "__init__.py").read_text(encoding="utf-8"))
    assignments = [
        node.value
        for node in registry.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "name2config" for target in node.targets
        )
    ]
    if len(assignments) != 1:
        raise RobotProtocolError("VLABench name2config literal is unavailable")
    series = ast.literal_eval(assignments[0])
    task_config = json.loads((configs / "task_config.json").read_bytes())
    horizons = {}
    for name in track:
        matches = [key for key, names in series.items() if name in names]
        if len(matches) != 1:
            raise RobotProtocolError(f"ambiguous VLABench task series: {name}")
        horizon = (
            task_config.get(matches[0], {}).get("evaluation", {}).get("max_episode_length", 200)
        )
        if type(horizon) is not int or not 0 < horizon <= 300:
            raise RobotProtocolError(f"invalid VLABench horizon for {name}")
        horizons[name] = horizon
    return track, horizons, hashlib.sha256(content).hexdigest()

