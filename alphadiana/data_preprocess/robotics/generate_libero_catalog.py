# Copyright 2026 TMLR Group
# Licensed under the Apache License, Version 2.0.

"""Regenerate harness task catalogs from explicit clean simulator checkouts."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.robotics.protocols.libero import (
    LIBERO_REVISION,
    LIBERO_SUITES,
    LIBEROPRO_REVISION,
    LIBEROPRO_SUITES,
)
from alphadiana.data_preprocess.robotics._prepare_libero.catalog import (
    LIBERO_SNAPSHOT_PATH,
    LIBEROPRO_SNAPSHOT_PATH,
    libero_rows,
    liberopro_task_names,
    write_catalog,
)
from alphadiana.data_preprocess.robotics._prepare_libero.checkout import benchmark_api
from alphadiana.data_preprocess.robotics._prepare_libero.provenance import verify_pinned_source
from alphadiana.data_preprocess.robotics._prepare_libero.rows import canonical_rows


def _factory(benchmarks: Mapping[str, Any], suite: str) -> Any:
    selected = next(
        (factory for name, factory in benchmarks.items() if str(name).lower() == suite.lower()),
        None,
    )
    if not callable(selected):
        raise ValueError(f"official checkout does not register suite {suite!r}")
    return selected


def generate_rows(benchmark: str, source_root: Path) -> list[dict[str, Any]]:
    """Read task identity once while the explicit checkout is pinned and clean."""

    if benchmark == "libero":
        verify_pinned_source(source_root, LIBERO_REVISION)
        with benchmark_api(source_root) as get_benchmark_dict:
            return [
                row
                for suite in LIBERO_SUITES
                for row in canonical_rows(
                    get_benchmark_dict,
                    suite=suite,
                    task_order_index=0,
                )
            ]
    if benchmark == "liberopro":
        verify_pinned_source(source_root, LIBEROPRO_REVISION)
        with benchmark_api(source_root) as get_benchmark_dict:
            benchmarks = get_benchmark_dict()
            if not isinstance(benchmarks, Mapping):
                raise RuntimeError("LIBERO-Pro get_benchmark_dict() must return a mapping")
            rows = []
            for suite in LIBEROPRO_SUITES:
                registry = _factory(benchmarks, suite)(0)
                task_count = int(registry.get_num_tasks())
                if task_count != 10:
                    raise ValueError(
                        f"official LIBERO-Pro suite {suite!r} must contain 10 tasks, "
                        f"found {task_count}"
                    )
                rows.extend(
                    {
                        "suite": suite,
                        "task_index": task_index,
                        "task_name": registry.get_task(task_index).name,
                    }
                    for task_index in range(task_count)
                )
            return rows
    raise ValueError(f"unsupported LIBERO catalog benchmark {benchmark!r}")


def _packaged_rows(benchmark: str, path: Path) -> list[dict[str, Any]]:
    if benchmark == "libero":
        return [row for suite in LIBERO_SUITES for row in libero_rows(suite, path)[0]]
    return [
        {"suite": suite, "task_index": index, "task_name": name}
        for suite in LIBEROPRO_SUITES
        for index, name in enumerate(liberopro_task_names(suite, path)[0])
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", required=True, choices=("libero", "liberopro"))
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify an existing packaged catalog instead of replacing it",
    )
    args = parser.parse_args(argv)
    output = args.output or (
        LIBERO_SNAPSHOT_PATH if args.benchmark == "libero" else LIBEROPRO_SNAPSHOT_PATH
    )
    rows = generate_rows(args.benchmark, args.source_root)
    if args.check:
        if _packaged_rows(args.benchmark, output) != rows:
            raise ValueError(
                f"packaged {args.benchmark} task catalog disagrees with the pinned checkout"
            )
        return 0
    write_catalog(output, benchmark=args.benchmark, rows=rows)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
