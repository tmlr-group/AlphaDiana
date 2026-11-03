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

"""Export the official target50 task catalog without importing any simulator.

This CLI replaces fixed-scene snapshot generation. No layouts, object pools,
instructions, seeds, or reset states are frozen into its output.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.robotics.sources import source
from alphadiana.data_preprocess.robotics.prepare_robocasa import (
    ROBOCASA_REVISION,
    ROBOSUITE_REVISION,
    SNAPSHOT_PATHS,
    SNAPSHOT_PROTOCOL_VERSION,
    SUITES,
    SUPPORTED_ROBOCASA_REVISIONS,
    _snapshot_rows,
    _validate_rows,
)

_REGISTRY = "robocasa/utils/dataset_registry.py"


def _literal(node: ast.AST) -> Any:
    """Read registry data constructors without running source imports or code."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in {"dict", "OrderedDict"} and not node.args:
            if any(item.arg is None for item in node.keywords):
                raise ValueError("Unsupported expansion in RoboCasa registry")
            return {item.arg: _literal(item.value) for item in node.keywords}
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_literal(item) for item in node.elts]
    if isinstance(node, ast.Dict):
        return {
            _literal(key): _literal(value)
            for key, value in zip(node.keys, node.values, strict=True)
        }
    return ast.literal_eval(node)


def _target_task_order(node: ast.AST, suites: dict[str, list[str]]) -> list[str]:
    """Resolve the official target50 concatenation without sorting or execution."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _target_task_order(node.left, suites) + _target_task_order(node.right, suites)
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "TARGET_TASKS"
    ):
        return suites[ast.literal_eval(node.slice)]
    raise ValueError("Unsupported official target50 task-order expression")


def _registry_rows(content: bytes) -> list[dict[str, Any]]:
    wanted = {"TARGET_TASKS", "ATOMIC_TASK_DATASETS", "COMPOSITE_TASK_DATASETS"}
    registry = {}
    task_order_node = None
    for node in ast.parse(content).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = node.targets[0]
            if isinstance(name, ast.Name) and name.id == "TASK_SET_REGISTRY":
                if not isinstance(node.value, ast.Call):
                    raise ValueError("Unsupported official task-set registry declaration")
                task_order_node = next(
                    (entry.value for entry in node.value.keywords if entry.arg == "target50"), None
                )
            if isinstance(name, ast.Name) and name.id in wanted:
                if name.id in registry:
                    raise ValueError(f"Duplicate RoboCasa registry assignment: {name.id}")
                registry[name.id] = _literal(node.value)
    if registry.keys() != wanted or task_order_node is None:
        raise ValueError("RoboCasa source is missing required official registries")
    rows = []
    horizons = {**registry["ATOMIC_TASK_DATASETS"], **registry["COMPOSITE_TASK_DATASETS"]}
    suites = registry["TARGET_TASKS"]
    task_suites = {name: suite for suite in SUITES for name in suites[suite]}
    for name in _target_task_order(task_order_node, suites):
        rows.append(
            dict(
                id=name, suite=task_suites[name], task_name=name, horizon=horizons[name]["horizon"]
            )
        )
    _validate_rows(rows)
    expected = {"atomic_seen": 18, "composite_seen": 16, "composite_unseen": 16}
    if {suite: sum(row["suite"] == suite for row in rows) for suite in SUITES} != expected:
        raise ValueError("RoboCasa target50 catalog must contain the official 18/16/16 tasks")
    return rows


def generate_rows(
    source_root: Path, source_revision: str = ROBOCASA_REVISION
) -> tuple[list[dict[str, Any]], str]:
    """Bind registry bytes to a clean, full-revision official Git checkout."""
    if source_revision not in SUPPORTED_ROBOCASA_REVISIONS:
        raise ValueError("unsupported RoboCasa source revision")
    source_root = source_root.resolve(strict=True)

    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(source_root), *args])

    if git("rev-parse", "HEAD").decode().strip() != source_revision:
        raise ValueError(f"RoboCasa catalog requires source revision {source_revision}")
    if git("status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("RoboCasa catalog requires clean tracked source")
    content = (source_root / _REGISTRY).read_bytes()
    if content != git("show", f"{source_revision}:{_REGISTRY}"):
        raise ValueError("RoboCasa registry content disagrees with the pinned Git blob")
    return _registry_rows(content), hashlib.sha256(content).hexdigest()


def write_catalog(
    output: Path,
    rows: list[dict[str, Any]],
    registry_sha256: str,
    source_revision: str = ROBOCASA_REVISION,
) -> None:
    if source_revision not in SUPPORTED_ROBOCASA_REVISIONS:
        raise ValueError("unsupported RoboCasa source revision")
    _validate_rows(rows)
    content = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode()
    metadata = {
        "protocol": {"version": SNAPSHOT_PROTOCOL_VERSION, "name": "openpi_task_catalog"},
        "upstream_pins": {"robocasa": source_revision, "robosuite": ROBOSUITE_REVISION},
        "source_registry": _REGISTRY,
        "source_registry_sha256": registry_sha256,
        "sha256": hashlib.sha256(content).hexdigest(),
        "row_count": len(rows),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(content)
    output.with_suffix(".meta.json").write_text(json.dumps(metadata, indent=2) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=None)
    parser.add_argument(
        "--source-revision", choices=sorted(SUPPORTED_ROBOCASA_REVISIONS), default=ROBOCASA_REVISION
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", type=Path, metavar="CATALOG")
    args = parser.parse_args(argv)
    rows, registry_digest = generate_rows(
        args.source_root or source("robocasa"), args.source_revision
    )
    if args.check is not None:
        metadata = json.loads(args.check.with_suffix(".meta.json").read_text())
        if metadata.get("source_registry_sha256") != registry_digest:
            raise ValueError("RoboCasa catalog source registry digest disagrees with the checkout")
        if _snapshot_rows(args.check, "all", args.source_revision) != rows:
            raise ValueError("RoboCasa catalog disagrees with the official source registry")
        return 0
    output = args.output or SNAPSHOT_PATHS[args.source_revision]
    write_catalog(output, rows, registry_digest, args.source_revision)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
