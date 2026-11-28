"""Write one frozen Apollo recipe per Fast case and the Diana experiment using them.

A method recipe names the agent (or Direct VLA), model and tools once. Each case
of a prepared Fast catalog then runs in its own fresh Apollo process: the
per-case recipe selects that task and rollout. Fast10 requests each exact layout.
The official-loop diagnostic carries forward the native worker's selected layout. Only the worker launch prefix
is copied from the composed method recipe; credentials stay in the method
recipe's own interpolations. ``apollo_robotics`` runs agents on fast10;
``apollo_direct_vla`` runs Direct VLA on fast10 or on the diagnostic
robodojo_fast5x50_officialloop_v1 catalog. A method recipe outside AlphaApollo's run
recipes, such as Diana's general baselines (``general_baselines/``), may inherit
them: they follow the method's own directory on the Hydra search path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from collections.abc import Sequence
from pathlib import Path

import yaml

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark
from alphadiana.data_preprocess.robotics.protocols import (
    robodojo_fast5x50,
    robodojo_fast10,
)
from alphadiana.harness.apollo.robotics.gate import MIN_AGENT_DEADLINE_S
from alphadiana.harness.apollo.robotics.worker import FAST_EPISODE_TIMEOUT_S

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
AGENT_TIMEOUT_S = MIN_AGENT_DEADLINE_S

# Diana-owned Apollo method recipes of the general RoboDojo baselines (Vanilla model and
# Pi coding agent), which inherit AlphaApollo's default recipes.
GENERAL_BASELINES = Path(__file__).with_name("general_baselines")


def apollo_run_recipes() -> Path:
    """AlphaApollo's run recipes in the installed AlphaApollo checkout."""

    import alphaapollo

    root = Path(alphaapollo.__file__).resolve().parents[1]
    return root / "examples" / "robotics" / "configs" / "runs"


def method_head(method: Path, search_path: Sequence[Path] = ()) -> dict:
    """The Hydra head of a recipe that inherits ``method``.

    ``search_path`` lists further recipe directories after the method's own, for a
    method that inherits recipes kept elsewhere.
    """

    if method.suffix.lower() != ".yaml":
        raise ValueError(f"method recipe {method} must use the .yaml extension")
    paths = [method.parent, *(p for p in search_path if p != method.parent)]
    return {
        "hydra": {"searchpath": [f"file://{p}" for p in paths]},
        "defaults": [method.stem, "_self_"],
    }


def serial_execution(execution: dict) -> dict:
    """Overrides that let a method's parallel-run settings run one case serially.

    Each case runs alone in its own Apollo process (``concurrency: 1``). A method
    composed for parallel streams, such as the harness recipes' ``task_timeout_s``
    or an episode split, is refused at that concurrency; Diana's agent deadline
    bounds the case instead. Settings the method does not use are left untouched.
    """
    overrides = {
        key: None
        for key in ("task_timeout_s", "worker_timeout_s")
        if execution.get(key)
    }
    if execution.get("parallel_unit", "task") != "task":
        overrides["parallel_unit"] = "task"
    if execution.get("episode_assignment", "contiguous") != "contiguous":
        overrides["episode_assignment"] = "contiguous"
    return overrides


def case_recipe(
    method: Path,
    task: dict,
    worker_command: list[str],
    *,
    clock: bool = True,
    search_path: Sequence[Path] = (),
    execution: dict | None = None,
) -> dict:
    case = task["case"]
    command = list(worker_command)
    if case["layout_id"] and task.get("protocol") != robodojo_fast5x50.PROTOCOL:
        command += ["--resume-layout-cursor", str(case["layout_id"])]
    recipe = {
        **method_head(method, search_path),
        "environment": {
            "options": {"backend": {"options": {"worker_command": command}}}
        },
        "execution": {
            "run_id": f"fast10-{case['case_id']}",
            **(execution or {}),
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
    search_path: Sequence[Path] = (),
    execution: dict | None = None,
) -> Path:
    scorer, protocols = AGENTS[agent]
    if not method.is_file():
        raise FileNotFoundError(method)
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
            method,
            stream,
            worker_command,
            clock=agent == "apollo_robotics",
            search_path=search_path,
            execution=execution,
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
                "search_path": [str(p) for p in search_path],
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
    if not method.is_file():
        raise FileNotFoundError(method)
    runs = apollo_run_recipes()
    search_path = [runs] if runs.is_dir() else []
    # Compose the method as its case recipes will: with the same search path.
    with tempfile.TemporaryDirectory() as tmp:
        head = Path(tmp) / f"head_{method.stem}.yaml"
        head.write_text(yaml.safe_dump(method_head(method, search_path)))
        composed = compose_config_mapping(head)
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
            search_path=search_path,
            execution=serial_execution(composed.get("execution") or {}),
        )
    )


if __name__ == "__main__":
    main()
