"""Prepare the pinned 60-case RoboDojo layout panel in the shared dataset format."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    PROTOCOL,
    ROBODOJO_REVISION,
    TASK_HORIZONS,
)
from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import native_panel
from alphadiana.data_preprocess.core import (
    BuildRequest,
    ExistingPolicy,
    OutputFormat,
    PreparedExample,
    prepare_dataset,
    raw_digest,
    task_uid,
)
from alphadiana.data_preprocess.io import default_root


def prepare(
    *,
    native_checkout,
    eval_seed=0,
    output_root=None,
    dataset_name="robodojo_panel60",
    dataset_version="v1",
    output_format=OutputFormat.PARQUET,
    if_exists=ExistingPolicy.REUSE,
    memory=False,
):
    from .protocols import robodojo_memory as memory_panel

    horizons = memory_panel.TASK_HORIZONS if memory else TASK_HORIZONS
    protocol = memory_panel.PROTOCOL if memory else PROTOCOL
    panel = native_panel(
        native_checkout=native_checkout,
        eval_seed=eval_seed,
        memory=memory,
    )
    for name in {case["runtime_task"] for case in panel["cases"]}:
        path = Path(native_checkout) / "task/RoboDojo/tasks" / f"{name}.py"
        limits = [
            node.value.value
            for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and any(isinstance(t, ast.Attribute) and t.attr == "step_lim" for t in node.targets)
        ]
        if limits != [horizons[name.removesuffix("_random")]]:
            raise ValueError(f"Native task horizon changed: {name}")
    request = BuildRequest(
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        data_source=f"robodojo://panel60/group/{eval_seed}/{panel['panel_sha256']}",
        revision=ROBODOJO_REVISION,
        splits=("test",),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )

    def normalize(raw, context):
        name = raw["task"]
        return PreparedExample(
            task_uid=task_uid(context.source_id, raw["case_id"]),
            source_id=context.source_id,
            source_record_id=raw["case_id"],
            source_order=context.source_order,
            split=context.split,
            group_id="robodojo",
            statement=name,
            domain="robotics",
            answer="environment",
            answer_type="none",
            grader_id="environment_success",
            env_payload={
                "benchmark": "robodojo",
                "environment_version": ROBODOJO_REVISION,
                "source_revision": ROBODOJO_REVISION,
                "protocol": protocol,
                "suite": "robodojo",
                "task_name": name,
                "task_index": raw["replica_id"],
                "task_order_index": 0,
                "initial_state_index": raw["rollout_index"],
                "native_task": raw["runtime_task"],
                "case": raw,
                "max_episode_steps": horizons[name],
                "panel_sha256": panel["panel_sha256"],
            },
            extra={"instruction_source": "native reset observation"},
            source_uri="https://github.com/RoboDojo-Benchmark/RoboDojo",
            source_revision=ROBODOJO_REVISION,
            dataset_license="unverified",
            original_content_owner="RoboDojo",
            original_content_license="unverified",
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    result = prepare_dataset(
        request,
        normalize,
        builder_name="robodojo",
        builder_version="1",
        source_rows={"test": panel["cases"]},
        build_options={
            "protocol": protocol,
            "evaluation_panel": panel,
            "instruction_source": "native reset observation",
        },
    )
    # The full verifier input is private; public rows carry only task labels.
    path = result.root / "private/robodojo_panel.json"
    content = json.dumps(panel, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text() != content:
        raise ValueError("Prepared RoboDojo panel sidecar changed")
    path.write_text(content)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-checkout", required=True)
    parser.add_argument("--eval-seed", type=int, choices=(0, 1, 2), default=0)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--dataset-name", default="robodojo_panel60")
    parser.add_argument("--dataset-version", default="v1")
    parser.add_argument("--output-format", choices=("parquet", "jsonl"), default="parquet")
    parser.add_argument("--memory", action="store_true", help="Four-task harness Memory comparison")
    args = parser.parse_args()
    result = prepare(**vars(args))
    print(result.root)


if __name__ == "__main__":
    main()
