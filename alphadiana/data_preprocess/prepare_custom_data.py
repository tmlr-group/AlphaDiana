"""Prepare user-supplied Parquet, JSONL, or JSON data with explicit column mapping."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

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
from alphadiana.data_preprocess.io import default_root, resolve_hub_revision

__all__ = ["prepare"]


BUILDER_NAME = "custom_data"
BUILDER_VERSION = "1"


def prepare(
    *,
    data_source: str,
    dataset_name: str,
    question_key: str,
    answer_key: str,
    output_root: Path | None = None,
    dataset_version: str = "v1",
    revision: str | None = None,
    splits: Sequence[str] = ("train",),
    id_key: str | None = None,
    metadata_keys: Sequence[str] = (),
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
    domain: str = "custom",
    grader_id: str = "exact_match",
    dataset_license: str = "unverified",
) -> PreparedDataset:
    """Prepare custom rows without allowing answer columns into public output."""

    split_names = tuple(splits)
    # ``statement`` and ``source_record_id`` are public projections, so pointing
    # either of them at the answer column would publish the gold answer no matter
    # how careful the rest of the mapping is.
    public_aliases = sorted(
        role
        for role, name in (("question_key", question_key), ("id_key", id_key))
        if name == answer_key
    )
    if public_aliases:
        raise ValueError(
            f"answer_key {answer_key!r} is also used as {public_aliases}; those columns are "
            "published in the public row and must not carry the answer"
        )
    if id_key is None and len(split_names) > 1:
        raise ValueError(
            "id_key is required when preparing more than one split; without it record ids "
            "fall back to per-split row positions, which collide across splits"
        )
    required_keys = {question_key, answer_key}
    if id_key is not None:
        required_keys.add(id_key)
    overlap = required_keys.intersection(metadata_keys)
    if overlap:
        raise ValueError(f"metadata_keys repeats protected columns: {sorted(overlap)}")
    local_source = Path(data_source).expanduser().exists()
    if revision is not None and local_source:
        raise ValueError(
            f"revision {revision!r} was given for the local source {data_source!r}; a local "
            "file has no Hub commit and is fingerprinted by its content, so recording the "
            "revision would claim provenance the build does not have"
        )
    # Build the request first: everything the caller stated is validated here,
    # before resolving a Hub commit spends a network round trip on a request
    # that cannot produce a build.
    request = BuildRequest(
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        data_source=data_source,
        revision=revision,
        splits=split_names,
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )
    if revision is None and not local_source:
        # Resolve now so the manifest names the exact commit that was read, even
        # though the caller did not have to look it up.
        revision = resolve_hub_revision(data_source)
        request = replace(request, revision=revision)
    source_uri = (
        Path(data_source).expanduser().resolve().as_uri()
        if local_source
        else f"https://huggingface.co/datasets/{data_source}"
    )

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        missing = sorted(key for key in required_keys if key not in raw)
        if missing:
            raise ValueError(f"custom row is missing required columns: {missing}")
        missing_metadata = sorted(key for key in metadata_keys if key not in raw)
        if missing_metadata:
            raise ValueError(f"custom row is missing metadata columns: {missing_metadata}")
        record_id = str(raw[id_key]).strip() if id_key is not None else str(context.source_order)
        statement = str(raw[question_key]).strip()
        answer = str(raw[answer_key]).strip()
        if not record_id or not statement or not answer:
            raise ValueError("custom id, question, and answer values must be non-empty")
        extra = {key: raw[key] for key in metadata_keys}
        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
            source_order=context.source_order,
            split=context.split,
            statement=statement,
            domain=domain,
            answer=answer,
            extra=extra,
            grader_id=grader_id,
            source_uri=source_uri,
            source_revision=revision or "local",
            dataset_license=dataset_license,
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return prepare_dataset(
        request,
        normalize,
        builder_name=BUILDER_NAME,
        builder_version=BUILDER_VERSION,
    )




def main(argv=None):
    """Compatibility command for the Core data preparation app."""
    from alphadiana._cli_compat import cli_module

    return cli_module('data_prepare_custom_data').main(argv)


if __name__ == "__main__":  # pragma: no cover - exercised through the module CLI
    raise SystemExit(main())
