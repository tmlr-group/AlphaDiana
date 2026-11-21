"""Write one frozen Apollo recipe per Fast case and the Diana experiment using them.

A method recipe names the agent (or Direct VLA), model and tools once. Each case
of a prepared Fast catalog then runs in its own fresh Apollo process: the
per-case recipe selects that task and rollout. Fast10 requests each exact layout.
The official-loop diagnostic carries forward the native worker's selected layout. Only the worker launch prefix
is copied from the composed method recipe; credentials stay in the method
recipe's own interpolations. ``apollo_robotics`` runs agents on fast10;
``apollo_direct_vla`` runs Direct VLA on fast10 or on the diagnostic
robodojo_fast5x50_officialloop_v1 catalog.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import yaml

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark
from alphadiana.data_preprocess.robotics.protocols import (
    robodojo_fast5x50,
    robodojo_fast10,
)
from alphadiana.integrations.apollo.robotics_worker import FAST_EPISODE_TIMEOUT_S

# Diana agent and paired scorer for each driver, and the catalogs it may run.
AGENTS = {
    "apollo_robotics": ("apollo_robotics_episode", {robodojo_fast10.PROTOCOL}),
    "apollo_direct_vla": (
        "apollo_direct_vla_episode",
        {robodojo_fast10.PROTOCOL, robodojo_fast5x50.PROTOCOL},
    ),
}

# Diana's process deadline must exceed Apollo's episode clock plus worker startup
# and evidence finalization; an Apollo-owned clock expiry stays a scored failure.
AGENT_TIMEOUT_S = 7800


def case_recipe(
    method: Path, task: dict, worker_command: list[str], *, clock: bool = True
) -> dict:
    case = task["case"]
    command = list(worker_command)
    if case["layout_id"] and task.get("protocol") != robodojo_fast5x50.PROTOCOL:
        command += ["--resume-layout-cursor", str(case["layout_id"])]
    recipe = {
        "hydra": {"searchpath": [f"file://{method.parent}"]},
        "defaults": [method.stem, "_self_"],
        "environment": {
            "options": {"backend": {"options": {"worker_command": command}}}
        },
        "execution": {
            "run_id": f"fast10-{case['case_id']}",
            "concurrency": 1,
            "resume": False,
            "coverage": {
                "suites": ["robodojo"],
                "tasks": [f"robodojo:{task['task_index']}:{task['task_name']}"],
                "rollouts": [case["rollout_index"]],
            },
        },
    }
    if clock:
        recipe["evaluation_profile"] = {"episode_timeout_s": FAST_EPISODE_TIMEOUT_S}
    return recipe


def write(
    *,
    method: Path,
    root: Path,
    dataset_name: str,
    python_executable: Path,
    output: Path,
    worker_command: list[str],
    agent: str = "apollo_robotics",
) -> Path:
    scorer, protocols = AGENTS[agent]
    tasks = RoboDojoBenchmark().load_tasks(
        {"root": str(root), "dataset_name": dataset_name}
    )
    if any(t.metadata["robotics"]["protocol"] not in protocols for t in tasks):
        raise ValueError(f"{agent} cannot run prepared dataset {dataset_name}")
    recipes = output / "recipes"
    recipes.mkdir(parents=True, exist_ok=False)
    paths = {}
    for task in tasks:
        stream = task.metadata["robotics"]
        path = recipes / f"{stream['case']['case_id']}.yaml"
        recipe = case_recipe(
            method, stream, worker_command, clock=agent == "apollo_robotics"
        )
        path.write_text(yaml.safe_dump(recipe))
        paths[task.task_id] = str(path)
    experiment = {
        "run_id": f"{dataset_name}_{method.stem}",
        "agent": {
            "name": agent,
            "version": "robotics-api.v1",
            "config": {
                "python_executable": str(python_executable),
                "timeout": AGENT_TIMEOUT_S,
                "config_paths": paths,
            },
        },
        "benchmark": {
            "name": "robodojo",
            "config": {"root": str(root), "dataset_name": dataset_name},
        },
        "scorer": {"name": scorer},
        "max_concurrent": 1,
        "num_samples": 1,
        "task_retries": 0,
        "redo_all": True,
        "output_dir": "results",
        "strict_report": True,
    }
    path = output / "experiment.yaml"
    path.write_text(yaml.safe_dump(experiment, sort_keys=False))
    # The method recipe is shared by every case recipe; record what was frozen.
    (output / "method.json").write_text(
        json.dumps(
            {
                "method_recipe": str(method),
                "method_sha256": hashlib.sha256(method.read_bytes()).hexdigest(),
                "worker_command": worker_command,
            },
            indent=2,
        )
    )
    return path


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--dataset-name", default="robodojo_fast10")
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--agent", choices=sorted(AGENTS), default="apollo_robotics")
    args = parser.parse_args(argv)
    from alphaapollo.workflows.config import compose_config_mapping

    method = args.method.resolve()
    composed = compose_config_mapping(method)
    command = composed["environment"]["options"]["backend"]["options"]["worker_command"]
    print(
        write(
            method=method,
            root=args.root.resolve(),
            dataset_name=args.dataset_name,
            python_executable=args.python,
            output=args.output.resolve(),
            worker_command=command,
            agent=args.agent,
        )
    )


if __name__ == "__main__":
    main()
