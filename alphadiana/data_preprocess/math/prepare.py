"""Load official Math catalogs and write public datasets with provenance.

Workflow configuration is owned by ``alphaapollo.workflows.prepare_math``.
The old recipe CLI fails with an explicit migration message instead of importing
that application back into the data layer.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from alphadiana.data_preprocess.math.task import metadata_record

BENCHMARKS = ("ale_bench", "horizon_math", "algotune")


def load_catalog(benchmark, options):
    if benchmark == "ale_bench":
        from alphadiana.data_preprocess.math.ale_bench import load_catalog as load

        return load(
            Path(options["data_dir"]),
            catalog_filename="problem_ids_lite.txt"
            if options.get("lite_version", False)
            else "problem_ids.txt",
        )
    if benchmark == "horizon_math":
        from alphadiana.data_preprocess.math.horizon_math.problem import load_tasks
        from alphadiana.data_preprocess.math.horizon_math.qualification import load_qualification

        root = Path(options["upstream_root"])
        tasks = load_tasks(root)
        qualification = load_qualification(root)
        if tuple(row["task_id"] for row in qualification) != tuple(t.input_id for t in tasks):
            raise ValueError("HorizonMath qualification differs from catalog order")
        return tasks
    if benchmark == "algotune":
        from alphadiana.data_preprocess.math.algotune import load_tasks

        return load_tasks(Path(options["upstream_root"]))
    raise ValueError(f"unknown Math benchmark {benchmark!r}")


def select_tasks(catalog, *, indices=None, official_ids=None, all_tasks=False):
    if sum((indices is not None, official_ids is not None, all_tasks)) != 1:
        raise ValueError("select exactly one of task indices, official IDs, or all tasks")
    identifiers = [t.input_id for t in catalog]
    if not identifiers or len(set(identifiers)) != len(identifiers):
        raise ValueError("official catalog must contain unique task IDs")
    if all_tasks:
        return tuple(range(len(catalog)))
    if official_ids is not None:
        if any(value not in identifiers for value in official_ids):
            raise ValueError("unknown official task ID")
        indices = [identifiers.index(value) for value in official_ids]
    if not indices or len(set(indices)) != len(indices):
        raise ValueError("task selection must be nonempty and contain no duplicates")
    if any(type(i) is not int or i < 0 or i >= len(catalog) for i in indices):
        raise ValueError("task index outside zero-based official catalog")
    return tuple(indices)


def write_dataset(benchmark, catalog, selected, output, options):
    """Write the selected public task rows, assets and manifest into a new directory."""
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    try:
        rows = []
        for i in selected:
            task = catalog[i]
            metadata = metadata_record(task.metadata)
            # Persist only public image files; never copy the official task zip.
            public_dir = metadata.get("public_asset_directory")
            if public_dir:
                from alphadiana.data_preprocess.math.ale_bench import (
                    load_task,
                    release_public_asset_directory,
                )

                materialized = load_task(
                    Path(options["data_dir"]), task.input_id, _materialize_public_assets=True
                )
                public_dir = materialized.metadata["public_asset_directory"]
                destination = output / "public-assets" / task.input_id
                try:
                    shutil.copytree(public_dir, destination)
                finally:
                    release_public_asset_directory(public_dir)
                metadata["public_asset_directory"] = str(destination)
            rows.append({"id": task.input_id, "problem": task.problem, **metadata})
        keys = sorted(set().union(*(set(row) - {"id", "problem"} for row in rows)))
        for row in rows:
            for key in keys:
                row.setdefault(key, None)
        data = output / "tasks.jsonl"
        data.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
        manifest = {
            "version": 1,
            "benchmark": benchmark,
            "catalog": [
                {"task_id": i, "official_task_id": t.input_id} for i, t in enumerate(catalog)
            ],
            "selected": list(selected),
            "dataset_sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
        }
        (output / "task_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    except BaseException:
        shutil.rmtree(output)
        raise
    return data, tuple(keys), manifest["dataset_sha256"]


_MIGRATION = (
    "Math recipe preparation moved to alphaapollo.workflows.prepare_math; "
    "run python -m alphaapollo.workflows.prepare_math with the same arguments. "
    "Python callers should import prepare from alphaapollo.workflows.prepare_math."
)


def prepare(*args, **kwargs):
    """Explain migration of the former Workflow recipe API."""
    raise ValueError(_MIGRATION)


def migration_message() -> str:
    return _MIGRATION


def main(argv=None):
    from alphadiana._cli_compat import cli_module

    return cli_module("data_math_legacy").main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
