"""Write the Fast-subset general baselines: ten served recipes and one experiment per mode.

The method template is AlphaApollo's ``robodojo_general_served.yaml``: the
fast10 profile (predict 50, execute 10), the 6000 s episode clock, the generic
robot interface and the shared external VLA service. Each Fast case gets one
frozen recipe on top of it, exactly as ``robodojo_fast10`` writes them, and the
same ten recipes serve both modes. Every mode gets its own Diana experiment
running ``apollo_robot_pi``. Model, endpoint, key and Pi locations stay
``${VAR}`` references that Diana expands when it loads the experiment, so no
credential is written to disk.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import yaml

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark

from .robodojo_fast10 import AGENT_TIMEOUT_S, case_recipe
from alphadiana.harness.apollo.robotics.robot_pi import DEFAULT_SYSTEM_PROMPT, IMAGE_INPUT, MODES, TRANSIENT_RETRY

PI_RUNTIME = {
    "llm-tools": {
        "runtime": "process",
        "pi_bin": "${PI_BIN}",
        "process_root": "${PI_PROCESS_ROOT}",
    },
    # Coding tools run only inside the Pi Podman image, away from host files.
    "pi-coding": {"image": "${PI_IMAGE}"},
}
PI_MODEL = {
    "model": "${OPENAI_MODEL_NAME}",
    "api_base": "${OPENAI_BASE_URL}",
    "api_key": "${OPENAI_API_KEY}",
    "reasoning": "medium",
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "input_modalities": list(IMAGE_INPUT),
    "transient_retry": dict(TRANSIENT_RETRY),
}


def write(
    *,
    method: Path,
    root: Path,
    dataset_name: str,
    python_executable: Path,
    output: Path,
    worker_command: list[str],
    gpu_slots: dict | None = None,
    reportable: bool = False,
    rd_setup_result: str | None = None,
    modes: tuple[str, ...] = tuple(MODES),
    case_ids: tuple[str, ...] | None = None,
    endpoint: str = "vllm",
    max_output_tokens: int | None = None,
) -> dict[str, Path]:
    if not modes or set(modes) - set(MODES):
        raise ValueError(f"modes must be among {sorted(MODES)}")
    tasks = RoboDojoBenchmark().load_tasks(
        {"root": str(root), "dataset_name": dataset_name}
    )
    if any(t.metadata["robotics"]["protocol"] != "robodojo_fast10_v1" for t in tasks):
        raise ValueError(f"{dataset_name} is not a prepared RoboDojo Fast dataset")
    recipes = output / "recipes"
    recipes.mkdir(parents=True, exist_ok=False)
    paths = {}
    for task in tasks:
        stream = task.metadata["robotics"]
        path = recipes / f"{stream['case']['case_id']}.yaml"
        path.write_text(yaml.safe_dump(case_recipe(method, stream, worker_command)))
        paths[task.task_id] = str(path)
    selection = {"root": str(root), "dataset_name": dataset_name}
    if case_ids:
        known = {t.metadata["robotics"]["case"]["case_id"] for t in tasks}
        if set(case_ids) - known:
            raise ValueError(f"unknown Fast case_ids: {sorted(set(case_ids) - known)}")
        selection["case_ids"] = list(case_ids)
    selected = len(case_ids) if case_ids else len(paths)
    slots = 1
    if gpu_slots is not None:
        slots = len(gpu_slots["gpus"]) * gpu_slots["per_gpu"]
    experiments = {}
    for mode in modes:
        config = {
            "python_executable": str(python_executable),
            "timeout": AGENT_TIMEOUT_S,
            "config_paths": paths,
            "mode": mode,
            # shared_setting: vllm endpoints budget output from the remaining
            # context; api endpoints use the provider's largest output cap.
            "endpoint": endpoint,
            "pi": {
                **PI_RUNTIME[mode],
                **PI_MODEL,
                **({"max_tokens": max_output_tokens} if endpoint == "api" else {}),
            },
        }
        if gpu_slots is not None:
            config["gpu_slots"] = gpu_slots
        if reportable:
            config["reportable"] = True
        if rd_setup_result is not None:
            config["rd_setup_result"] = rd_setup_result
        experiment = {
            "run_id": f"robodojo_fast10_general_{mode.replace('-', '_')}",
            "agent": {
                "name": "apollo_robot_pi",
                "version": "general-baseline.v1",
                "config": config,
            },
            "benchmark": {"name": "robodojo", "config": selection},
            "scorer": {"name": "apollo_robotics_episode"},
            "max_concurrent": min(slots, selected),
            "num_samples": 1,
            "task_retries": 0,
            "redo_all": True,
            "output_dir": "results",
            "strict_report": True,
        }
        path = output / mode / "experiment.yaml"
        path.parent.mkdir()
        path.write_text(yaml.safe_dump(experiment, sort_keys=False))
        experiments[mode] = path
    (output / "method.json").write_text(
        json.dumps(
            {
                "method_recipe": str(method),
                "method_sha256": hashlib.sha256(method.read_bytes()).hexdigest(),
                "worker_command": worker_command,
                "modes": list(modes),
            },
            indent=2,
        )
    )
    return experiments


def _slots(args) -> dict | None:
    if args.gpus is None:
        return None
    return {
        "gpus": [int(part) for part in args.gpus.split(",") if part.strip()],
        "per_gpu": args.per_gpu,
        "worker_port_base": args.worker_port_base,
        "stagger_s": args.stagger_s,
    }


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--method", required=True, type=Path, help="robodojo_general_served.yaml"
    )
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--dataset-name", default="robodojo_fast10")
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--gpus", help="comma-separated host GPU indices for gpu_slots")
    parser.add_argument("--per-gpu", type=int, default=1)
    parser.add_argument("--worker-port-base", type=int, default=19200)
    parser.add_argument("--stagger-s", type=float, default=180)
    parser.add_argument("--reportable", action="store_true")
    parser.add_argument("--rd-setup-result")
    parser.add_argument(
        "--case-ids", help="comma-separated Fast case IDs (default: all ten)"
    )
    parser.add_argument(
        "--endpoint",
        choices=("vllm", "api"),
        default="vllm",
        help="vllm: Qwen gateways with /tokenize; api: hosted providers (GPT, DeepSeek)",
    )
    parser.add_argument(
        "--max-output-tokens",
        type=int,
        help="api endpoints: the largest output the provider accepts",
    )
    args = parser.parse_args(argv)
    from alphaapollo.workflows.config import compose_config_mapping

    method = args.method.resolve()
    composed = compose_config_mapping(method)
    command = composed["environment"]["options"]["backend"]["options"]["worker_command"]
    experiments = write(
        method=method,
        root=args.root.resolve(),
        dataset_name=args.dataset_name,
        python_executable=args.python,
        output=args.output.resolve(),
        worker_command=command,
        gpu_slots=_slots(args),
        reportable=args.reportable,
        rd_setup_result=args.rd_setup_result,
        modes=tuple(part.strip() for part in args.modes.split(",") if part.strip()),
        case_ids=tuple(
            part.strip() for part in (args.case_ids or "").split(",") if part.strip()
        )
        or None,
        endpoint=args.endpoint,
        max_output_tokens=args.max_output_tokens,
    )
    for path in experiments.values():
        print(path)


if __name__ == "__main__":
    main()
