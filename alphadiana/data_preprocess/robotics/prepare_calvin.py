"""Prepare the official CALVIN LH-MTLC evaluation chains from pinned checkouts.

The formal sources are ``third_party/calvin`` and ``third_party/calvin_env`` at
the revisions recorded by the repository gitlinks. Preparation enumerates the
official 1,000 chains through upstream ``get_sequences(1000)`` and emits one row
per chain. It reads no ``.npz`` frames, downloads no corpus, and starts no
simulator: a chain's ``(robot_obs, scene_obs)`` is reconstructed at reset from
its recorded symbolic initial condition, exactly as upstream does.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import quote

from alphadiana.data_preprocess.core import (
    BuildRequest,
    ExistingPolicy,
    OutputFormat,
    PreparedDataset,
    prepare_dataset,
)
from alphadiana.data_preprocess.io import default_root
from alphadiana.data_preprocess.robotics._prepare_calvin.checkout import chain_enumeration
from alphadiana.data_preprocess.robotics._prepare_calvin.provenance import (
    PINNED_CALVIN_ENV_REVISION,
    PINNED_CALVIN_REVISION,
    require_pinned_source,
)
from alphadiana.data_preprocess.robotics._prepare_calvin.rows import (
    CALVIN_SUITE,
    DEFAULT_SPLIT,
    OFFICIAL_NUM_SEQUENCES,
    canonical_normalizer,
    canonical_rows,
    nonempty_string,
)

__all__ = [
    "CALVIN_SUITE",
    "OFFICIAL_NUM_SEQUENCES",
    "PINNED_CALVIN_ENV_REVISION",
    "PINNED_CALVIN_REVISION",
    "prepare",
]

BUILDER_NAME = "calvin"
# 2 added the evaluator Task identity (task_index, task_name,
# initial_state_index) to the payload. The upstream enumeration is unchanged, so
# the source fingerprint is too; without this bump `reuse` would return a
# pre-identity build that reads cleanly and then fails at plan time.
BUILDER_VERSION = "2"


def prepare(
    *,
    environment_version: str | None = None,
    num_sequences: int = OFFICIAL_NUM_SEQUENCES,
    dataset_name: str | None = None,
    output_root: Path | None = None,
    dataset_version: str = "v1",
    split: str | None = None,
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
    dataset_license: str = "unverified",
    original_content_owner: str = "unverified",
    original_content_license: str = "unverified",
) -> PreparedDataset:
    """Prepare the official evaluation chains from the pinned submodules.

    ``environment_version`` defaults to a label naming both pins, because a
    CALVIN result is only interpretable against the ``(calvin, calvin_env)``
    pair. An explicit value is still accepted so a caller can record a runtime
    it has separate evidence for; the evaluation profile and runtime preflight
    stay responsible for enforcing that label.
    """

    source = require_pinned_source()
    environment_version = (
        source.environment_version
        if environment_version is None
        else nonempty_string(environment_version, field="environment_version")
    )
    split_name = DEFAULT_SPLIT if split is None else nonempty_string(split, field="split")
    dataset_license = nonempty_string(dataset_license, field="dataset_license")
    original_content_owner = nonempty_string(
        original_content_owner,
        field="original_content_owner",
    )
    original_content_license = nonempty_string(
        original_content_license,
        field="original_content_license",
    )

    source_id = dataset_name or CALVIN_SUITE
    source_name = (
        "calvin://pinned/"
        f"{quote(source.calvin_revision, safe='')}/"
        f"{quote(CALVIN_SUITE, safe='')}/"
        f"{num_sequences}"
    )
    request = BuildRequest(
        dataset_name=source_id,
        dataset_version=dataset_version,
        data_source=source_name,
        revision=source.calvin_revision,
        splits=(split_name,),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )

    with chain_enumeration(source.calvin_root) as enumeration:
        rows = canonical_rows(enumeration, num_sequences=num_sequences)

    return prepare_dataset(
        request,
        canonical_normalizer(
            environment_version=environment_version,
            source_revision=source.calvin_revision,
            calvin_env_revision=source.calvin_env_revision,
            dataset_license=dataset_license,
            original_content_owner=original_content_owner,
            original_content_license=original_content_license,
        ),
        builder_name=BUILDER_NAME,
        builder_version=BUILDER_VERSION,
        build_options={
            "source_mode": "pinned-submodule",
            "suite": CALVIN_SUITE,
            "num_sequences": num_sequences,
            "environment_version": environment_version,
            "source_revision": source.calvin_revision,
            "calvin_env_revision": source.calvin_env_revision,
            "dataset_license": dataset_license,
            "original_content_owner": original_content_owner,
            "original_content_license": original_content_license,
        },
        source_rows={split_name: rows},
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--environment-version",
        help=(
            "Runtime compatibility label recorded in prepared tasks; defaults to a "
            "label naming both the calvin and calvin_env pins."
        ),
    )
    parser.add_argument(
        "--num-sequences",
        type=int,
        default=OFFICIAL_NUM_SEQUENCES,
        help=(
            "Official chain count; defaults to 1000. Any other value produces a "
            "different enumeration, not a prefix of the official one, so it is a "
            "diagnostic build rather than the benchmark."
        ),
    )
    parser.add_argument(
        "--dataset-name",
        help="Prepared Dataset name; defaults to the CALVIN LH-MTLC suite name.",
    )
    parser.add_argument("--dataset-version", default="v1")
    parser.add_argument(
        "--splits",
        help="Prepared split name; defaults to test.",
    )
    parser.add_argument("--output-root", type=Path, default=default_root())
    parser.add_argument(
        "--format", choices=[item.value for item in OutputFormat], default="parquet"
    )
    parser.add_argument(
        "--if-exists", choices=[item.value for item in ExistingPolicy], default="reuse"
    )
    parser.add_argument("--dataset-license", default="unverified")
    parser.add_argument("--original-content-owner", default="unverified")
    parser.add_argument("--original-content-license", default="unverified")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    splits = (
        None
        if args.splits is None
        else tuple(split.strip() for split in args.splits.split(",") if split.strip())
    )
    if args.splits is not None and len(splits or ()) != 1:
        parser.error("CALVIN preparation accepts exactly one --splits value")
    prepared = prepare(
        environment_version=args.environment_version,
        num_sequences=args.num_sequences,
        dataset_name=args.dataset_name,
        dataset_version=args.dataset_version,
        split=(splits or (None,))[0],
        output_root=args.output_root,
        output_format=args.format,
        if_exists=args.if_exists,
        dataset_license=args.dataset_license,
        original_content_owner=args.original_content_owner,
        original_content_license=args.original_content_license,
    )
    print(prepared.root)
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through the module CLI
    raise SystemExit(main())
