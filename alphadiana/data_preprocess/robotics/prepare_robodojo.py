"""Prepare pinned RoboDojo diagnostic panels or the explicit official task set."""

from __future__ import annotations

import ast
import json
from pathlib import Path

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
from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    PROTOCOL,
    ROBODOJO_REVISION,
    TASK_HORIZONS,
)
from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import native_panel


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
    extra_episode_steps=0,
    official_full=False,
    fast=False,
    official_loop=False,
):
    from .protocols import robodojo_fast5x50 as fast5x50
    from .protocols import robodojo_fast10 as fast10
    from .protocols import robodojo_memory as memory_panel
    from .protocols import robodojo_official as official

    if type(extra_episode_steps) is not int or extra_episode_steps < 0:
        raise ValueError("extra_episode_steps must be a nonnegative integer")
    if memory and extra_episode_steps:
        raise ValueError(
            "extra_episode_steps is not supported by the memory comparison"
        )
    if official_full and (memory or extra_episode_steps):
        raise ValueError(
            "Official RoboDojo cannot select memory or extra_episode_steps"
        )
    if (fast or official_loop) and (
        memory or official_full or fast + official_loop > 1 or extra_episode_steps
    ):
        raise ValueError(
            "The RoboDojo Fast subset cannot select another panel or extra_episode_steps"
        )
    horizons = (
        official.TASK_HORIZONS
        if official_full
        else fast10.TASK_HORIZONS
        if fast
        else fast5x50.TASK_HORIZONS
        if official_loop
        else memory_panel.TASK_HORIZONS
        if memory
        else TASK_HORIZONS
    )
    protocol = (
        official.PROTOCOL
        if official_full
        else fast10.PROTOCOL
        if fast
        else fast5x50.PROTOCOL
        if official_loop
        else memory_panel.PROTOCOL
        if memory
        else PROTOCOL
    )
    panel = native_panel(
        native_checkout=native_checkout,
        eval_seed=eval_seed,
        memory=memory,
        official_full=official_full,
        fast=fast,
        official_loop=official_loop,
    )
    for name in {case["runtime_task"] for case in panel["cases"]}:
        path = Path(native_checkout) / "task/RoboDojo/tasks" / f"{name}.py"
        limits = [
            node.value.value
            for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and any(
                isinstance(t, ast.Attribute) and t.attr == "step_lim"
                for t in node.targets
            )
        ]
        if limits != [horizons[name.removesuffix("_random")]]:
            raise ValueError(f"Native task horizon changed: {name}")
    selection = (
        "official"
        if official_full
        else "fast10"
        if fast
        else "fast5x50_officialloop"
        if official_loop
        else "panel60"
    )
    data_source = f"robodojo://{selection}/group/{eval_seed}/{panel['panel_sha256']}"
    extension = {}
    if extra_episode_steps:
        data_source += f"/extra-steps/{extra_episode_steps}"
        extension["extra_episode_steps"] = extra_episode_steps
    request = BuildRequest(
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        data_source=data_source,
        revision=ROBODOJO_REVISION,
        splits=("test",),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )

    def normalize(raw, context):
        name = raw["task"]
        record_id = raw["case_id"]
        if extra_episode_steps:
            record_id += f"__extra_steps_{extra_episode_steps}"
        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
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
                "max_episode_steps": horizons[name] + extra_episode_steps,
                "panel_sha256": panel["panel_sha256"],
                **extension,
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
            **extension,
        },
    )
    # The full verifier input is private; public rows carry only task labels.
    path = result.root / "private/robodojo_panel.json"
    content = json.dumps(panel, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text() != content:
        raise ValueError("Prepared RoboDojo panel sidecar changed")
    path.write_text(content)
    return result
