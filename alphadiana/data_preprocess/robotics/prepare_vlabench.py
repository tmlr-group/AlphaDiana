# Copyright 2026 TMLR Group
# Licensed under the Apache License, Version 2.0.

"""Prepare the pinned VLABench track-1 catalog without importing its simulator."""

from __future__ import annotations

import argparse
from pathlib import Path

from alphadiana.data_preprocess.robotics.protocols.vlabench_contracts import (
    ACTION_FORMAT,
    ENVIRONMENT_VERSION,
    REVISION,
    TRACK,
)
from alphadiana.data_preprocess.robotics.protocols.vlabench_track import (
    read_track,
    verify_checkout,
)
from alphadiana.data_preprocess.robotics.sources import source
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
    source_root: Path | None = None,
    output_root: Path | None = None,
    output_format="parquet",
    if_exists="reuse",
):
    checkout = (source_root or source("vlabench")).resolve()
    verify_checkout(checkout)
    track, horizons, digest = read_track(checkout)
    rows = [
        {
            "task_name": name,
            "task_index": task_index,
            "initial_state_index": index,
            "max_episode_steps": horizons[name],
        }
        for task_index, name in enumerate(track)
        for index in range(50)
    ]
    request = BuildRequest(
        dataset_name="vlabench_track1",
        dataset_version="v1",
        data_source=f"vlabench://{REVISION}/{TRACK}",
        revision=REVISION,
        splits=("test",),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )

    def normalize(raw, context):
        record_id = f"{raw['task_name']}:{raw['initial_state_index']}"
        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
            source_order=context.source_order,
            split=context.split,
            group_id=TRACK,
            statement=raw["task_name"],
            domain="robotics",
            answer="environment",
            answer_type="none",
            env_payload={
                "benchmark": "vlabench",
                "environment_version": ENVIRONMENT_VERSION,
                "source_revision": REVISION,
                "protocol": "openpi",
                "action_format": ACTION_FORMAT,
                "suite": TRACK,
                "track_sha256": digest,
                "task_order_index": 0,
                **raw,
            },
            extra={"instruction_source": "live_official_episode"},
            grader_id="environment_success",
            source_uri=f"https://github.com/OpenMOSS/VLABench/tree/{REVISION}",
            source_revision=REVISION,
            dataset_license="unverified",
            original_content_owner="OpenMOSS",
            original_content_license="unverified",
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return prepare_dataset(
        request,
        normalize,
        builder_name="vlabench",
        builder_version="1",
        source_rows={"test": rows},
        build_options={"source_revision": REVISION, "track_sha256": digest, "protocol": "openpi"},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--output-root", type=Path, default=default_root())
    parser.add_argument(
        "--format", choices=[item.value for item in OutputFormat], default="parquet"
    )
    parser.add_argument(
        "--if-exists", choices=[item.value for item in ExistingPolicy], default="reuse"
    )
    args = parser.parse_args(argv)
    result = prepare(
        source_root=args.source_root,
        output_root=args.output_root,
        output_format=args.format,
        if_exists=args.if_exists,
    )
    print(result.root)


if __name__ == "__main__":
    main()
