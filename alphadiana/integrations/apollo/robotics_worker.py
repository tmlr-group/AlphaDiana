"""Execute one manifest-bound Apollo robot episode in an owned child process."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def check_episode(expected: dict, episode: dict) -> None:
    """Reject a differently paired episode before starting any live resources."""
    if expected.get("benchmark") != "liberopro":
        raise ValueError("Apollo robotics adapter currently supports liberopro only")
    index = expected["initial_state_start"] + expected["episode_index"]
    wanted = {
        "suite": expected["suite"],
        "task_index": expected["task_index"],
        "reset_seed": expected["seed"],
        "initial_state_index": index,
        "rollout_index": index,
        "policy_horizon": expected["horizon"],
        "settling_steps": 10,
        "prediction_horizon": 10,
        "replan_steps": 5,
    }
    for key, value in wanted.items():
        if type(episode.get(key)) is not type(value) or episode.get(key) != value:
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    task = episode["task"]
    if task["benchmark"] != expected["benchmark"]:
        raise ValueError("Apollo episode benchmark differs from the Diana task")
    metadata = task["backend_metadata"]
    if metadata["task_name"] != expected["task_name"]:
        raise ValueError("Apollo episode task_name differs from the Diana task")
    for name in ("bddl", "init_states"):
        if metadata.get(f"asset_{name}_sha256") != expected["asset_sha256"][name]:
            raise ValueError(f"Apollo episode {name} asset differs from the Diana task")


def execute(request: dict) -> None:
    # Optional provider imports belong to execution, never Diana's base import.
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import (
        build_robotics_episode_plan,
        load_configured_robotics,
        read_robotics_episode_plan,
        run_robotics_evaluation,
    )

    path = Path(request["config_path"])
    if hashlib.sha256(path.read_bytes()).hexdigest() != request["config_sha256"]:
        raise ValueError("Apollo configuration changed after Diana dispatch")
    config = load_configured_robotics(path)
    if not callable(read_robotics_episode_plan):
        raise ValueError("Apollo provider lacks the verified robotics readback API")
    if config.driver.type != "agent":
        raise ValueError("Apollo robotics adapter requires an agent driver")
    if config.execution.resume or config.execution.concurrency != 1:
        raise ValueError("Apollo robotics adapter requires serial, fresh execution")
    if config.memory is not None:
        raise ValueError("Apollo robotics adapter requires task-isolated execution")
    if config.workflow is not None and config.workflow.ensemble is not None:
        raise ValueError("Apollo robotics adapter does not run ensembles")
    inputs = load_prepared_inputs(config)
    episodes = build_robotics_episode_plan(config, inputs, driver_identity="preflight")
    if len(episodes) != 1:
        raise ValueError("Apollo robotics adapter requires exactly one planned episode")
    check_episode(request["expected"], episodes[0].to_dict())
    run_robotics_evaluation(
        config, inputs=inputs, workdir=Path(request["output_root"]), resume=False
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    args = parser.parse_args()
    execute(json.loads(args.request.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
