# Copyright 2026 TMLR Group
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Prepare official RoboCasa target50 tasks without constructing simulator scenes.

Each row identifies one task. The evaluator owns the fifty reset ordinals;
the official Gym reset supplies each episode's sampled instruction.
Legacy fixed-scene snapshots must be regenerated, never relabeled.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.robotics.protocols.robocasa import (
    ISSUE613_ROBOCASA_REVISION,
    ROBOCASA_REVISION,
    ROBOSUITE_REVISION,
    SUPPORTED_ROBOCASA_REVISIONS,
)
from alphadiana.data_preprocess.core import (
    BuildRequest,
    ExistingPolicy,
    NormalizeContext,
    OutputFormat,
    PreparedDataset,
    PreparedExample,
    prepare_dataset,
    raw_digest,
    task_uid,
)
from alphadiana.data_preprocess.io import default_root

BUILDER_NAME = "robocasa"
BUILDER_VERSION = "5"
SNAPSHOT_PROTOCOL_VERSION = 3
SNAPSHOT_PATH = Path(__file__).resolve().parent / "snapshots" / "robocasa365_target50.jsonl"
SNAPSHOT_PATHS = {
    ROBOCASA_REVISION: SNAPSHOT_PATH,
    ISSUE613_ROBOCASA_REVISION: SNAPSHOT_PATH.with_name("robocasa365_target50_issue613.jsonl"),
}
SUITES = frozenset({"atomic_seen", "composite_seen", "composite_unseen"})
ENVIRONMENT_VERSION = f"robocasa-{ROBOCASA_REVISION}+robosuite-{ROBOSUITE_REVISION}"
_ROW_FIELDS = {"id", "suite", "task_name", "horizon"}


def _validate_rows(rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError("RoboCasa task catalog is empty")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != _ROW_FIELDS:
            raise ValueError(
                "RoboCasa requires task-level catalog rows; regenerate legacy scene "
                "snapshots with generate_robocasa_snapshot"
            )
        name = row["task_name"]
        if not isinstance(name, str) or not name or name.strip() != name or row["id"] != name:
            raise ValueError("RoboCasa catalog id must equal its non-empty task_name")
        if name in seen:
            raise ValueError(f"RoboCasa catalog has duplicate task {name!r}")
        seen.add(name)
        if row["suite"] not in SUITES:
            raise ValueError(f"RoboCasa catalog has unknown suite {row['suite']!r}")
        if type(row["horizon"]) is not int or row["horizon"] <= 0:
            raise ValueError(f"RoboCasa task {name!r} requires a positive integer horizon")


def _snapshot_rows(
    path: Path, suite: str, source_revision: str = ROBOCASA_REVISION
) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(
            f"RoboCasa catalog missing: {path}; export it with "
            "generate_robocasa_snapshot --source-root <official robocasa checkout>"
        )
    content = path.read_bytes()
    meta_path = path.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or meta.get("protocol") != {
        "version": SNAPSHOT_PROTOCOL_VERSION,
        "name": "openpi_task_catalog",
    }:
        raise ValueError(
            "Unsupported RoboCasa snapshot protocol; regenerate legacy scene snapshots "
            "with generate_robocasa_snapshot, then rebuild prepared datasets"
        )
    if meta.get("upstream_pins") != {
        "robocasa": source_revision,
        "robosuite": ROBOSUITE_REVISION,
    }:
        raise ValueError("RoboCasa catalog upstream pins disagree with the official protocol")
    if meta.get("sha256") != hashlib.sha256(content).hexdigest():
        raise ValueError("RoboCasa catalog content digest disagrees with its sidecar")
    rows = [json.loads(line) for line in content.splitlines() if line.strip()]
    _validate_rows(rows)
    if meta.get("row_count") != len(rows):
        raise ValueError("RoboCasa catalog row_count disagrees with its sidecar")
    selected = rows if suite == "all" else [row for row in rows if row["suite"] == suite]
    if not selected:
        raise ValueError(f"RoboCasa catalog carries no rows for suite {suite!r}")
    return selected


def prepare(
    *,
    environment_version: str,
    suite: str,
    source_revision: str,
    scene_split: str = "pretrain",
    extra_episode_steps: int = 0,
    dataset_license: str = "unverified",
    original_content_owner: str = "unverified",
    original_content_license: str = "unverified",
    dataset_name: str | None = None,
    data_source: str | None = None,
    output_root: Path | None = None,
    dataset_version: str = "v1",
    splits: Sequence[str] = ("train",),
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
) -> PreparedDataset:
    """Build one private metadata row per official task, with no sampled scene."""
    if (
        source_revision not in SUPPORTED_ROBOCASA_REVISIONS
        or environment_version != f"robocasa-{source_revision}+robosuite-{ROBOSUITE_REVISION}"
    ):
        raise ValueError("RoboCasa preparation requires the official OpenPI source revisions")
    if suite not in SUITES | {"all"}:
        raise ValueError(f"RoboCasa suite must be one of {sorted(SUITES | {'all'})}")
    if scene_split not in {"pretrain", "target"}:
        raise ValueError("RoboCasa scene_split must be pretrain or target")
    if type(extra_episode_steps) is not int or extra_episode_steps < 0:
        raise ValueError("RoboCasa extra_episode_steps must be a nonnegative integer")
    if len(splits) != 1:
        raise ValueError("RoboCasa prepares exactly one dataset split per build")
    source_path = (
        Path(data_source).expanduser().resolve() if data_source else SNAPSHOT_PATHS[source_revision]
    )
    suite_rows = _snapshot_rows(source_path, suite, source_revision)
    task_indexes = {
        (suite_name, name): index
        for suite_name in SUITES
        for index, name in enumerate(
            row["task_name"] for row in suite_rows if row["suite"] == suite_name
        )
    }
    request = BuildRequest(
        dataset_name=dataset_name or f"robocasa365_{suite}",
        dataset_version=dataset_version,
        data_source=f"robocasa://catalog/{source_path.name}/{suite}",
        revision=None,
        splits=tuple(splits),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        name, row_suite = raw["task_name"], raw["suite"]
        return PreparedExample(
            task_uid=task_uid(context.source_id, name),
            source_id=context.source_id,
            source_record_id=name,
            source_order=context.source_order,
            split=context.split,
            group_id=row_suite,
            statement=name,
            domain="robotics",
            answer="environment",
            answer_type="none",
            env_payload={
                "benchmark": "robocasa",
                "environment_version": environment_version,
                "protocol": "openpi",
                "action_format": "robocasa365_12d",
                "source_revision": source_revision,
                "robosuite_revision": ROBOSUITE_REVISION,
                "suite": row_suite,
                "task_name": name,
                "task_order_index": 0,
                "task_index": task_indexes[row_suite, name],
                "split": scene_split,
                "max_episode_steps": raw["horizon"] + extra_episode_steps,
                **({"extra_episode_steps": extra_episode_steps} if extra_episode_steps else {}),
            },
            extra={"source_suite_key": "suite", "source_fields": sorted(raw)},
            grader_id="environment_success",
            source_uri=source_path.as_uri(),
            source_revision="local",
            dataset_license=dataset_license,
            original_content_owner=original_content_owner,
            original_content_license=original_content_license,
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return prepare_dataset(
        request,
        normalize,
        builder_name=BUILDER_NAME,
        builder_version=BUILDER_VERSION,
        source_rows={splits[0]: suite_rows},
        build_options={
            "environment_version": environment_version,
            "suite": suite,
            "source_revision": source_revision,
            "scene_split": scene_split,
            **({"extra_episode_steps": extra_episode_steps} if extra_episode_steps else {}),
            "snapshot_protocol_version": SNAPSHOT_PROTOCOL_VERSION,
        },
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-source",
        help=f"Local task catalog path. Omitted, the vendored {SNAPSHOT_PATH.name} is used.",
    )
    parser.add_argument(
        "--environment-version",
        required=True,
        help="The robocasa+robosuite checkout that generated the rows, as "
        "robocasa-<40-character sha>+robosuite-<40-character sha>; recorded in every "
        "private row and cross-checked against the catalog sidecar's source pins.",
    )
    parser.add_argument(
        "--suite",
        required=True,
        choices=sorted(SUITES | {"all"}),
        help="One suite, or all suites for the canonical target50 evaluation.",
    )
    parser.add_argument(
        "--source-revision",
        required=True,
        help="Full 40-character commit SHA of the pinned robocasa checkout; must "
        "match the Profile's benchmark_revision and the catalog sidecar's "
        "source pin.",
    )
    parser.add_argument(
        "--dataset-license",
        default="unverified",
        help="License of the generated manifest; unverified unless evidence is recorded.",
    )
    parser.add_argument(
        "--original-content-owner",
        default="unverified",
        help="Owner of the upstream content the manifest derives from.",
    )
    parser.add_argument(
        "--original-content-license",
        default="unverified",
        help="License of the upstream content the manifest derives from.",
    )
    parser.add_argument("--scene-split", choices=("pretrain", "target"), default="pretrain")
    parser.add_argument(
        "--extra-episode-steps",
        type=int,
        default=0,
        help="Diagnostic extension of each official task horizon.",
    )
    parser.add_argument("--output-root", type=Path, default=default_root())
    parser.add_argument("--dataset-name", default=None)
    parser.add_argument("--dataset-version", default="v1")
    parser.add_argument("--splits", default="train")
    parser.add_argument(
        "--format", choices=[item.value for item in OutputFormat], default="parquet"
    )
    parser.add_argument(
        "--if-exists", choices=[item.value for item in ExistingPolicy], default="reuse"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    prepared = prepare(
        environment_version=args.environment_version,
        suite=args.suite,
        scene_split=args.scene_split,
        extra_episode_steps=args.extra_episode_steps,
        source_revision=args.source_revision,
        dataset_license=args.dataset_license,
        original_content_owner=args.original_content_owner,
        original_content_license=args.original_content_license,
        dataset_name=args.dataset_name,
        data_source=args.data_source,
        output_root=args.output_root,
        dataset_version=args.dataset_version,
        splits=tuple(split.strip() for split in args.splits.split(",") if split.strip()),
        output_format=args.format,
        if_exists=args.if_exists,
    )
    print(prepared.root)
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through the module CLI
    raise SystemExit(main())
