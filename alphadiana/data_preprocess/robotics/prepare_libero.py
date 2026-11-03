"""Prepare canonical LIBERO task metadata from the packaged harness catalog.

The catalog was generated from the simulator revision pinned by the harness
image. Preparation needs no simulator checkout or import and emits one immutable
row per Task. Episode ordinals select Initial States at evaluation time.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from alphadiana.data_preprocess.robotics.protocols.libero import LIBERO_REVISION
from alphadiana.data_preprocess.core import (
    BuildRequest,
    ExistingPolicy,
    OutputFormat,
    PreparedDataset,
    prepare_dataset,
)
from alphadiana.data_preprocess.io import default_root
from alphadiana.data_preprocess.robotics._prepare_libero.catalog import (
    LIBERO_SNAPSHOT_PATH,
    libero_rows,
)
from alphadiana.data_preprocess.robotics._prepare_libero.rows import (
    DEFAULT_SPLIT,
    LIBERO_SUITES,
    canonical_normalizer,
    nonempty_string,
    nonnegative_integer,
    suite_name,
)

__all__ = [
    "LIBERO_ENVIRONMENT_VERSION",
    "LIBERO_SUITES",
    "PINNED_LIBERO_REVISION",
    "prepare",
]

BUILDER_NAME = "libero"
BUILDER_VERSION = "10"
PINNED_LIBERO_REVISION = LIBERO_REVISION
LIBERO_ENVIRONMENT_VERSION = f"libero-{PINNED_LIBERO_REVISION}"


def prepare(
    *,
    suite: str,
    environment_version: str | None = None,
    task_order_index: int = 0,
    dataset_name: str | None = None,
    output_root: Path | None = None,
    dataset_version: str = "v2",
    split: str | None = None,
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
    dataset_license: str = "unverified",
    original_content_owner: str = "unverified",
    original_content_license: str = "unverified",
) -> PreparedDataset:
    """Prepare official task rows from the packaged harness catalog.

    ``environment_version`` is retained as a migration check. Callers cannot
    relabel the pinned source as another runtime environment.
    """

    normalized_suite = suite_name(suite)
    if dataset_version != "v2":
        raise ValueError("LIBERO task-row datasets require dataset_version='v2'")
    if environment_version is not None:
        environment_version = nonempty_string(
            environment_version,
            field="environment_version",
        )
        if environment_version != LIBERO_ENVIRONMENT_VERSION:
            raise ValueError(
                "LIBERO environment_version is derived from the pinned source; "
                f"expected {LIBERO_ENVIRONMENT_VERSION!r}"
            )
    environment_version = LIBERO_ENVIRONMENT_VERSION
    task_order_index = nonnegative_integer(task_order_index, field="task_order_index")
    if task_order_index != 0:
        raise ValueError("the packaged LIBERO harness catalog supports only task_order_index=0")
    split_name = (
        DEFAULT_SPLIT[normalized_suite] if split is None else nonempty_string(split, field="split")
    )
    dataset_license = nonempty_string(dataset_license, field="dataset_license")
    original_content_owner = nonempty_string(
        original_content_owner,
        field="original_content_owner",
    )
    original_content_license = nonempty_string(
        original_content_license,
        field="original_content_license",
    )

    source_revision = PINNED_LIBERO_REVISION
    rows, catalog_digest = libero_rows(normalized_suite)
    source_id = dataset_name or normalized_suite
    source_name = f"libero://catalog/{LIBERO_SNAPSHOT_PATH.name}/{normalized_suite}"
    request = BuildRequest(
        dataset_name=source_id,
        dataset_version=dataset_version,
        data_source=source_name,
        revision=source_revision,
        splits=(split_name,),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )

    return prepare_dataset(
        request,
        canonical_normalizer(
            suite=normalized_suite,
            environment_version=environment_version,
            source_revision=source_revision,
            dataset_license=dataset_license,
            original_content_owner=original_content_owner,
            original_content_license=original_content_license,
        ),
        builder_name=BUILDER_NAME,
        builder_version=BUILDER_VERSION,
        build_options={
            "source_mode": "packaged-harness-task-catalog",
            "catalog_sha256": catalog_digest,
            "suite": normalized_suite,
            "task_order_index": task_order_index,
            "environment_version": environment_version,
            "source_revision": source_revision,
            "dataset_license": dataset_license,
            "original_content_owner": original_content_owner,
            "original_content_license": original_content_license,
        },
        source_rows={split_name: rows},
    )




def main(argv=None):
    """Compatibility command for the Core data preparation app."""
    from alphadiana._cli_compat import cli_module

    return cli_module('data_robotics_prepare_libero').main(argv)


if __name__ == "__main__":  # pragma: no cover - exercised through the module CLI
    raise SystemExit(main())
