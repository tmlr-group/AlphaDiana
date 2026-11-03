# Copyright 2026 TMLR Group
# Licensed under the Apache License, Version 2.0.

"""Regenerate harness task catalogs from explicit clean simulator checkouts."""

from __future__ import annotations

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


def build_catalog(benchmark: str, source_root: Path, *, output: Path | None = None, check: bool = False) -> Path | None:
    """Verify or persist a catalog from its pinned source checkout."""
    output = output or (LIBERO_SNAPSHOT_PATH if benchmark == "libero" else LIBEROPRO_SNAPSHOT_PATH)
    rows = generate_rows(benchmark, source_root)
    if check:
        if _packaged_rows(benchmark, output) != rows:
            raise ValueError(f"packaged {benchmark} task catalog disagrees with the pinned checkout")
        return None
    write_catalog(output, benchmark=benchmark, rows=rows)
    return output


def main(argv=None):
    """Compatibility command for the Core data preparation app."""
    from alphadiana._cli_compat import cli_module

    return cli_module('data_robotics_generate_libero_catalog').main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
