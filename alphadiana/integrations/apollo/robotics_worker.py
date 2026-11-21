"""Execute one manifest-bound Apollo robot episode in an owned child process."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from alphadiana.data_preprocess.robotics.protocols import (
    robodojo_fast5x50,
    robodojo_fast10,
)

# Apollo drivers the Diana adapters dispatch. Every registered apollo_* agent and
# scorer must name one of them (checked by tests).
APOLLO_DRIVERS = frozenset({"agent", "direct", "replay"})


FAST_PROTOCOL = robodojo_fast10.PROTOCOL
OFFICIAL_LOOP_PROTOCOL = robodojo_fast5x50.PROTOCOL

# Decoding is part of each protocol; Panel60 keeps its diagnostic values.
_PANEL_DECODING = {"prediction_horizon": 50, "replan_steps": 10}
_DECODING = {
    module.PROTOCOL: {
        "prediction_horizon": module.PREDICTION_HORIZON,
        "replan_steps": module.REPLAN_STEPS,
    }
    for module in (robodojo_fast10, robodojo_fast5x50)
}

# The Fast subset's per-episode wall clock (eval_setting.md), started by Apollo
# before environment initialization.
FAST_EPISODE_TIMEOUT_S = 6000


def _check_robodojo_episode(expected: dict, episode: dict, driver: str) -> None:
    if expected["protocol"] == robodojo_fast5x50.PROTOCOL and driver != "direct":
        raise ValueError("The Fast official-loop diagnostic is a Direct VLA check only")
    case = expected["case"]
    wanted = {
        "suite": "robodojo",
        "task_index": expected["task_index"],
        # The Profile names the published evaluation group. The worker's
        # reset seed is separately bound by the complete native case below.
        "reset_seed": case["eval_seed"],
        "initial_state_index": case["layout_id"],
        "rollout_index": case["rollout_index"],
        "policy_horizon": expected["horizon"],
        "settling_steps": 0,
        **_DECODING.get(expected["protocol"], _PANEL_DECODING),
        "simulator_seed_scope": "episode",
    }
    for key, value in wanted.items():
        if type(episode.get(key)) is not type(value) or episode[key] != value:
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    task = episode["task"]
    if (
        task.get("benchmark") != "robodojo"
        or task.get("environment_version") != expected["environment_version"]
    ):
        raise ValueError("Apollo RoboDojo task environment differs from the Diana task")
    metadata = task["backend_metadata"]
    for key in (
        "suite",
        "task_index",
        "task_name",
        "native_task",
        "source_revision",
        "protocol",
        "panel_sha256",
        "case",
    ):
        actual, value = metadata.get(key), expected[key]
        if type(actual) is not type(value) or json.dumps(
            actual, sort_keys=True, allow_nan=False
        ) != json.dumps(value, sort_keys=True, allow_nan=False):
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    for key, value in {
        "extra_episode_steps": expected["extra_episode_steps"],
        "max_episode_steps": expected["horizon"],
    }.items():
        actual = metadata.get(key, 0 if key == "extra_episode_steps" else None)
        if type(actual) is not type(value) or actual != value:
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    if expected["protocol"] in _DECODING:
        # An agent always runs under the Fast clock; a Direct harness stream or a
        # model-free replay (diagnostic, no model time) may leave it to the native
        # step limit, but never sets another value.
        untimed = driver in {"direct", "replay"}
        allowed = (FAST_EPISODE_TIMEOUT_S,) + ((None,) if untimed else ())
        if episode.get("episode_timeout_s") not in allowed:
            raise ValueError(
                f"Apollo episode episode_timeout_s must be {FAST_EPISODE_TIMEOUT_S} s "
                "for the Fast subset"
            )


def check_robodojo_reset(expected: dict, evidence: dict) -> None:
    """Bind the layout the native worker actually reset to the Fast case."""
    if expected.get("protocol") != FAST_PROTOCOL:
        return
    case = expected["case"]
    try:
        selected = evidence["reset"]["info"]["native_reset"]["metadata"]
        identity = dict(selected["evaluation_case"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Apollo evidence lacks the native reset layout") from exc
    for key, actual in (
        ("eval_seed", selected.get("eval_seed")),
        ("layout_id", selected.get("layout_id")),
        ("case_id", identity.get("case_id")),
        ("layout_id", identity.get("layout_id")),
    ):
        if type(actual) is not type(case[key]) or actual != case[key]:
            raise ValueError(f"Native reset {key} differs from the Fast case")


def check_episode(expected: dict, episode: dict, driver: str = "agent") -> None:
    """Reject a differently paired episode before starting any live resources."""
    benchmark = expected.get("benchmark")
    if benchmark == "robodojo":
        _check_robodojo_episode(expected, episode, driver)
        return
    if benchmark not in {"liberopro", "robocasa"}:
        raise ValueError("Apollo robotics adapter supports liberopro and robocasa")
    index = (
        expected["initial_state_start"] + expected["episode_index"]
        if benchmark == "liberopro"
        else 0
    )
    wanted = {
        "suite": expected["suite"],
        "task_index": expected["task_index"],
        "reset_seed": expected["seed"],
        "initial_state_index": index,
        "rollout_index": index,
        "policy_horizon": expected["horizon"],
        "settling_steps": 10 if benchmark == "liberopro" else 0,
        "prediction_horizon": 10 if benchmark == "liberopro" else 50,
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
    if benchmark == "liberopro":
        for name in ("bddl", "init_states"):
            if metadata.get(f"asset_{name}_sha256") != expected["asset_sha256"][name]:
                raise ValueError(
                    f"Apollo episode {name} asset differs from the Diana task"
                )
    else:
        for key, value in {
            "suite": expected["suite"],
            "task_index": expected["task_index"],
            "action_format": "robocasa365_12d",
            "protocol": "openpi",
            "split": expected["split"],
            "source_revision": expected["source_revision"],
            "robosuite_revision": expected["robosuite_revision"],
            "max_episode_steps": expected["horizon"],
            "extra_episode_steps": expected["extra_episode_steps"],
        }.items():
            actual = metadata.get(key, 0 if key == "extra_episode_steps" else None)
            if type(actual) is not type(value) or actual != value:
                raise ValueError(f"Apollo episode {key} differs from the Diana task")
        environment_version = f"robocasa-{expected['source_revision']}+robosuite-{expected['robosuite_revision']}"
        if task.get("environment_version") != environment_version:
            raise ValueError(
                "Apollo episode environment_version differs from the Diana task"
            )
        if episode.get("simulator_seed_scope") != "task_environment":
            raise ValueError("Apollo RoboCasa requires task_environment seeding")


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
    if request["expected"].get("protocol") == OFFICIAL_LOOP_PROTOCOL:
        from alphaapollo.workflows.config import compose_config_mapping
        from alphaapollo.workflows.robotics import parse_robotics_run_config
        from alphadiana.integrations.apollo.robodojo_layouts import (
            apply_official_cursor,
        )

        mapping = compose_config_mapping(path)
        apply_official_cursor(
            mapping, request["expected"]["case"], request.get("layout_cursor")
        )
        config = parse_robotics_run_config(mapping, base_dir=path.parent)
    else:
        config = load_configured_robotics(path)
    if not callable(read_robotics_episode_plan):
        raise ValueError("Apollo provider lacks the verified robotics readback API")
    driver = request.get("driver", "agent")
    if driver not in APOLLO_DRIVERS or config.driver.type != driver:
        raise ValueError(
            f"Apollo robotics adapter requires the selected {driver} driver"
        )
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
    check_episode(request["expected"], episodes[0].to_dict(), driver)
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
