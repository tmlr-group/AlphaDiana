"""Prepare an AIME dataset from Hugging Face Hub or local tabular files."""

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


BUILDER_NAME = "aime"
BUILDER_VERSION = "1"


def _first_present(raw: Mapping[str, Any], names: Sequence[str], label: str) -> tuple[str, Any]:
    for name in names:
        if name in raw and raw[name] is not None:
            return name, raw[name]
    raise ValueError(f"AIME row is missing {label}; tried {list(names)}")


def _normalize_answer(value: Any) -> str:
    if isinstance(value, bool):
        raise ValueError("AIME answer must be an integer, not bool")
    if isinstance(value, int):
        answer = str(value)
    elif isinstance(value, float) and value.is_integer():
        answer = str(int(value))
    elif isinstance(value, str):
        answer = value.strip()
    else:
        raise ValueError(f"unsupported AIME answer type: {type(value).__name__}")
    if not answer.isdigit() or not 0 <= int(answer) <= 999:
        raise ValueError(f"AIME answer must be an integer in [0, 999], got {answer!r}")
    return answer


def _year(raw: Mapping[str, Any], dataset_name: str) -> str:
    if raw.get("year") is not None:
        return str(raw["year"])
    digits = "".join(character for character in dataset_name if character.isdigit())
    return digits[:4] if len(digits) >= 4 else ""


def prepare(
    *,
    data_source: str,
    dataset_name: str,
    output_root: Path | None = None,
    dataset_version: str = "v1",
    revision: str | None = None,
    splits: Sequence[str] = ("train",),
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
    dataset_license: str = "CC-BY-NC-SA-4.0",
    original_content_owner: str = "MAA AMC",
    original_content_license: str = "unverified",
) -> PreparedDataset:
    """Prepare AIME rows while keeping answer-bearing fields private."""

    local_source = Path(data_source).expanduser().exists()
    if revision is not None and local_source:
        raise ValueError(
            f"revision {revision!r} was given for the local source {data_source!r}; a local "
            "file has no Hub commit and is fingerprinted by its content, so recording the "
            "revision would claim provenance the build does not have"
        )
    format_value = OutputFormat(output_format)
    policy = ExistingPolicy(if_exists)
    # Build the request first: everything the caller stated is validated here,
    # before resolving a Hub commit spends a network round trip on a request
    # that cannot produce a build.
    request = BuildRequest(
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        data_source=data_source,
        revision=revision,
        splits=tuple(splits),
        output_root=(output_root or default_root()),
        output_format=format_value,
        if_exists=policy,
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
    source_revision = revision or "local"

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        statement_key, statement_value = _first_present(
            raw, ("problem", "question", "statement"), "problem statement"
        )
        answer_key, answer_value = _first_present(raw, ("answer", "solution"), "answer")
        id_key, id_value = _first_present(
            raw,
            ("id", "problem_idx", "problem_id", "source_record_id"),
            "record id",
        )
        statement = str(statement_value).strip()
        record_id = str(id_value).strip()
        if not statement or not record_id:
            raise ValueError("AIME statement and record id must be non-empty")
        mapped = {statement_key, answer_key, id_key, "url", "year"}
        extra = {key: value for key, value in raw.items() if key not in mapped}
        year = _year(raw, dataset_name)
        if year:
            extra["year"] = year
        row_source_uri = str(raw.get("url") or source_uri)
        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
            source_order=context.source_order,
            split=context.split,
            statement=statement,
            answer=_normalize_answer(answer_value),
            answer_type="integer",
            extra=extra,
            grader_id="integer_answer",
            source_uri=row_source_uri,
            source_revision=source_revision,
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
    )




def main(argv=None):
    """Compatibility command for the Core data preparation app."""
    from alphadiana._cli_compat import cli_module

    return cli_module('data_prepare_aime').main(argv)


if __name__ == "__main__":  # pragma: no cover - exercised through the module CLI
    raise SystemExit(main())
