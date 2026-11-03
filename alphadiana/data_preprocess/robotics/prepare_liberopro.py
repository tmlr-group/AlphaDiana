"""Prepare harness-backed LIBERO-Pro rows from pinned published assets.

Task order comes from AlphaApollo's verified packaged catalog. Task inputs come
from one immutable Hugging Face revision. Preparation never imports a simulator
checkout or generates assets while preparing or scoring.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.request import urlopen

from alphadiana.data_preprocess.robotics.protocols.libero import (
    LIBEROPRO_ASSET_REVISION,
    LIBEROPRO_REVISION,
    LIBEROPRO_SUITES,
)
from alphadiana.data_preprocess.robotics.protocols.libero import (
    published_instruction as _instruction,
)
from alphadiana.data_preprocess.robotics.sources import VERSIONS
from alphadiana.data_preprocess.core import (
    BuildRequest,
    ExistingPolicy,
    OutputFormat,
    PreparedDataset,
    PreparedExample,
    prepare_dataset,
    raw_digest,
    task_uid,
)
from alphadiana.data_preprocess.io import default_root
from alphadiana.data_preprocess.robotics._prepare_libero.catalog import (
    LIBEROPRO_SNAPSHOT_PATH,
    liberopro_task_names,
)

__all__ = [
    "LIBEROPRO_SUITES",
    "LIBEROPRO_UNAVAILABLE_SUITES",
    "LIBEROPRO_ENVIRONMENT_VERSION",
    "LIBEROPRO_SOURCE_REVISION",
    "prepare",
    "prepare_assets",
]

BUILDER_NAME = "liberopro"
BUILDER_VERSION = "4"
LIBEROPRO_SOURCE_URI = "https://github.com/Zxy-MLlab/LIBERO-PRO"
LIBEROPRO_SOURCE_REVISION = LIBEROPRO_REVISION
LIBEROPRO_HF_REVISION = LIBEROPRO_ASSET_REVISION
LIBEROPRO_ENVIRONMENT_VERSION = (
    f"liberopro-{LIBEROPRO_SOURCE_REVISION}+assets-{LIBEROPRO_HF_REVISION}"
)
# SHA-256 of the canonical ``path\tblob_oid\n`` mapping returned by the
# pinned HF tree API.  This makes the offline snapshot cache independently
# verifiable instead of trusting a caller-edited manifest or cache.
LIBEROPRO_HF_TREE_SHA256 = VERSIONS["liberopro-asset-tree-sha256"]
_UNPUBLISHED_PERTURBATIONS = ("env",)
LIBEROPRO_UNAVAILABLE_SUITES = tuple(
    f"{suite}_{kind}"
    for suite in ("libero_goal", "libero_spatial", "libero_10", "libero_object")
    for kind in _UNPUBLISHED_PERTURBATIONS
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _initial_state_count(path: Path) -> int:
    try:
        import torch

        states = torch.load(path, map_location="cpu", weights_only=False)
    except Exception as exc:  # noqa: BLE001 - identify the asset failure
        raise ValueError(f"cannot load LIBERO-Pro initial states {path}: {exc}") from exc
    try:
        count = len(states)
    except TypeError as exc:
        raise ValueError(f"LIBERO-Pro initial states are not a sequence: {path}") from exc
    if count < 50:
        raise ValueError(
            f"LIBERO-Pro asset has {count} initial states, expected at least 50: {path}"
        )
    return count


def _trusted_asset_manifest(asset_root: Path) -> tuple[str, dict[str, str]]:
    """Load the revision-specific manifest shipped beside an HF snapshot."""

    path = asset_root / "manifest.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError(
            f"LIBERO-Pro asset snapshot must include a regular manifest at {path}; "
            "run this module with --asset-root <snapshot> --prepare-assets first"
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"LIBERO-Pro asset snapshot must include a trusted manifest at {path}; "
            "run this module with --asset-root <snapshot> --prepare-assets first"
        ) from exc
    if raw.get("hf_revision") != LIBEROPRO_HF_REVISION:
        raise ValueError("LIBERO-Pro asset manifest revision does not match the pinned HF revision")
    files = raw.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("LIBERO-Pro asset manifest must contain a non-empty files mapping")
    normalized: dict[str, str] = {}
    for relative, digest in files.items():
        candidate = Path(relative) if isinstance(relative, str) else None
        if (
            not isinstance(relative, str)
            or not relative
            or relative != relative.strip()
            or candidate is None
            or candidate.is_absolute()
            or not candidate.parts
            or ".." in candidate.parts
            or not isinstance(digest, str)
            or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        ):
            raise ValueError(
                "LIBERO-Pro asset manifest entries must be safe paths with SHA-256 digests"
            )
        normalized[relative] = digest
    manifest_id = hashlib.sha256(
        "".join(f"{key}\t{normalized[key]}\n" for key in sorted(normalized)).encode()
    ).hexdigest()
    declared_id = raw.get("manifest_id")
    if declared_id is not None and declared_id != manifest_id:
        raise ValueError(
            "LIBERO-Pro declared manifest_id disagrees with its canonical files mapping"
        )
    return manifest_id, normalized


@lru_cache(maxsize=8)
def _hf_file_oids(asset_root: Path) -> dict[str, str]:
    """Return immutable file identities from the pinned HF tree revision.

    ``prepare_assets`` stores the verified tree metadata under
    ``.cache/huggingface/trees``. Prefer that pinned cache so
    offline GPU workers can validate assets; fall back to the HF API when the
    cache is absent.
    """

    cache_path = asset_root / ".cache" / "huggingface" / "trees" / f"{LIBEROPRO_HF_REVISION}.json"
    if cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            cached_files = cached.get("files", {})
            files = {
                path: value["blob_id"]
                for path, value in cached_files.items()
                if isinstance(path, str)
                and isinstance(value, dict)
                and isinstance(value.get("blob_id"), str)
            }
        except (OSError, json.JSONDecodeError, AttributeError, TypeError, KeyError) as exc:
            raise ValueError(f"invalid pinned LIBERO-Pro HF tree cache: {cache_path}") from exc
        if files and _hf_tree_digest(files) == LIBEROPRO_HF_TREE_SHA256:
            return files
        raise ValueError(f"pinned LIBERO-Pro HF tree cache digest mismatch: {cache_path}")

    url = (
        "https://huggingface.co/api/datasets/zhouxueyang/LIBERO-Pro/tree/"
        f"{LIBEROPRO_HF_REVISION}?recursive=true&expand=false&limit=1000"
    )
    try:
        with urlopen(url, timeout=30) as response:  # noqa: S310 - pinned HTTPS URL
            entries = json.load(response)
    except Exception as exc:  # noqa: BLE001 - preserve a reproducibility failure
        raise ValueError(f"cannot resolve pinned LIBERO-Pro HF tree: {exc}") from exc
    if not isinstance(entries, list):
        raise ValueError("pinned LIBERO-Pro HF tree response is not a file list")
    files = {
        entry["path"]: entry["oid"]
        for entry in entries
        if isinstance(entry, dict)
        and isinstance(entry.get("path"), str)
        and isinstance(entry.get("oid"), str)
        and entry.get("type") == "file"
    }
    if not files:
        raise ValueError("pinned LIBERO-Pro HF tree contains no files")
    if _hf_tree_digest(files) != LIBEROPRO_HF_TREE_SHA256:
        raise ValueError("pinned LIBERO-Pro HF tree digest does not match the pinned revision")
    return files


def _hf_tree_digest(files: dict[str, str]) -> str:
    canonical = "".join(f"{path}\t{files[path]}\n" for path in sorted(files))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _git_blob_oid(path: Path) -> str:
    data = path.read_bytes()
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def _verify_trusted_asset(
    asset_root: Path,
    relative: str,
    trusted_files: dict[str, str],
    upstream_files: dict[str, str] | None = None,
) -> None:
    expected = trusted_files.get(relative)
    local = asset_root / relative
    if expected is None:
        raise ValueError(f"LIBERO-Pro asset is absent from the trusted manifest: {relative}")
    if not local.is_file() or _sha256(local) != expected:
        raise ValueError(f"LIBERO-Pro asset does not match the trusted manifest: {relative}")
    if upstream_files is not None:
        upstream_oid = upstream_files.get(relative)
        if upstream_oid is None:
            raise ValueError(f"LIBERO-Pro asset is absent from the pinned HF tree: {relative}")
        if _git_blob_oid(local) != upstream_oid:
            raise ValueError(
                f"LIBERO-Pro asset does not match the pinned HF tree identity: {relative}"
            )


def _write_new_asset_metadata(path: Path, data: dict[str, Any]) -> None:
    """Publish a complete metadata file without replacing an existing one."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.link(staged, path)
        finally:
            staged.unlink()


def prepare_assets(*, asset_root: Path) -> Path:
    """Verify downloaded native cells and freeze their input manifest, without unpickling."""

    suites = [
        suite
        for suite in LIBEROPRO_SUITES
        if any((asset_root / folder / suite).exists() for folder in ("bddl_files", "init_files"))
    ]
    if not suites:
        raise ValueError(f"no published LIBERO-Pro cell directories found at {asset_root}")
    upstream_files = _hf_file_oids(asset_root)
    files: dict[str, str] = {}
    for suite in suites:
        for folder, extension in (("bddl_files", ".bddl"), ("init_files", ".pruned_init")):
            prefix = f"{folder}/{suite}/"
            paths = sorted(
                path
                for path in upstream_files
                if path.startswith(prefix) and path.endswith(extension)
            )
            if not paths:
                raise ValueError(f"pinned HF tree has no {extension} assets for {suite}")
            for relative in paths:
                path = asset_root / relative
                if not path.is_file():
                    raise ValueError(f"incomplete LIBERO-Pro cell {suite}: missing {relative}")
                files[relative] = _sha256(path)
                _verify_trusted_asset(asset_root, relative, files, upstream_files)

    manifest_path = asset_root / "manifest.json"
    if manifest_path.exists():
        _, existing_files = _trusted_asset_manifest(asset_root)
        if existing_files != files:
            raise ValueError(
                "existing LIBERO-Pro manifest does not match the downloaded cells; "
                "prepare a separate snapshot directory instead of replacing it"
            )

    cache_path = asset_root / ".cache" / "huggingface" / "trees" / f"{LIBEROPRO_HF_REVISION}.json"
    if not cache_path.exists():
        _write_new_asset_metadata(
            cache_path,
            {"files": {path: {"blob_id": oid} for path, oid in upstream_files.items()}},
        )
    if not manifest_path.exists():
        _write_new_asset_metadata(
            manifest_path, {"hf_revision": LIBEROPRO_HF_REVISION, "files": files}
        )
    return manifest_path


def _normalizer(*, suite: str, output_version: str):
    def normalize(raw: dict[str, Any], context: Any) -> PreparedExample:
        payload = {
            "benchmark": "liberopro",
            "environment_version": output_version,
            "source_kind": "packaged_harness_task_catalog",
            "source_revision": LIBEROPRO_SOURCE_REVISION,
            "asset_manifest_id": raw["asset_manifest_id"],
            "suite": raw["suite"],
            "perturbation": raw["perturbation"],
            "task_order_index": 0,
            "task_index": raw["task_index"],
            "task_name": raw["task_name"],
            "problem_folder": raw["problem_folder"],
            # The suite registry identifies a task by its file names.  The
            # manifest paths identify the immutable published assets that the
            # backend must actually open.
            "bddl_file": raw["bddl_file"].split("/")[-1],
            "init_states_file": raw["init_states_file"].split("/")[-1],
            "asset_bddl_path": raw["bddl_file"],
            "asset_init_states_path": raw["init_states_file"],
            "asset_bddl_sha256": raw["bddl_sha256"],
            "asset_init_states_sha256": raw["init_states_sha256"],
            "initial_state_count": raw["initial_state_count"],
            "protocol": "openpi",
            "action_format": "libero_7d",
        }
        return PreparedExample(
            task_uid=task_uid(context.source_id, raw["source_record_id"]),
            source_id=context.source_id,
            source_record_id=raw["source_record_id"],
            source_order=context.source_order,
            split=context.split,
            group_id=suite,
            statement=raw["instruction"],
            domain="robotics",
            answer="environment",
            answer_type="none",
            env_payload=payload,
            extra={
                "source_fields": sorted(raw),
                "source_metadata": {"hf_revision": LIBEROPRO_HF_REVISION},
            },
            grader_id="environment_success",
            source_uri=LIBEROPRO_SOURCE_URI,
            source_revision=LIBEROPRO_SOURCE_REVISION,
            dataset_license="unverified",
            original_content_owner="unverified",
            original_content_license="unverified",
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return normalize


def prepare(
    *,
    asset_root: Path,
    suite: str,
    output_root: Path | None = None,
    output_format: OutputFormat | str = OutputFormat.PARQUET,
    if_exists: ExistingPolicy | str = ExistingPolicy.REUSE,
    environment_version: str | None = None,
    dataset_version: str = "v2",
) -> PreparedDataset:
    if suite not in LIBEROPRO_SUITES and suite not in LIBEROPRO_UNAVAILABLE_SUITES:
        raise ValueError(f"unsupported LIBERO-Pro suite {suite!r}")
    if dataset_version != "v2":
        raise ValueError("LIBERO-Pro task-row datasets require dataset_version='v2'")
    _base, perturbation = suite.rsplit("_", 1)
    if perturbation == "env":
        raise ValueError("LIBERO-Pro env assets are not published in the pinned HF revision")
    if environment_version is not None and environment_version != LIBEROPRO_ENVIRONMENT_VERSION:
        raise ValueError(
            "LIBERO-Pro environment_version is derived from the pinned source and assets; "
            f"expected {LIBEROPRO_ENVIRONMENT_VERSION!r}"
        )
    environment_version = LIBEROPRO_ENVIRONMENT_VERSION
    bddl_root = Path(asset_root) / "bddl_files" / suite
    init_root = Path(asset_root) / "init_files" / suite
    if not bddl_root.is_dir() or not init_root.is_dir():
        raise ValueError(
            f"missing LIBERO-Pro asset directory for {suite}: {bddl_root} / {init_root}"
        )
    manifest_id, trusted_files = _trusted_asset_manifest(Path(asset_root))
    upstream_files = _hf_file_oids(Path(asset_root))
    rows: list[dict[str, Any]] = []
    task_names, catalog_digest = liberopro_task_names(suite)
    if len(task_names) != 10:
        raise ValueError(
            f"LIBERO-Pro suite {suite} must contain exactly 10 tasks, found {len(task_names)}"
        )
    for index, task_name in enumerate(task_names):
        bddl = bddl_root / f"{task_name}.bddl"
        if not bddl.is_file():
            raise ValueError(
                f"official task {task_name!r} is missing from the published asset snapshot: {bddl}"
            )
        init = init_root / f"{bddl.stem}.pruned_init"
        if not init.is_file():
            raise ValueError(f"missing initial-state file for {bddl.name}: {init}")
        bddl_relative = str(bddl.relative_to(asset_root))
        init_relative = str(init.relative_to(asset_root))
        _verify_trusted_asset(Path(asset_root), bddl_relative, trusted_files, upstream_files)
        _verify_trusted_asset(Path(asset_root), init_relative, trusted_files, upstream_files)
        count = _initial_state_count(init)
        instruction = _instruction(bddl)
        rows.append(
            {
                "source_record_id": f"{suite}:{index}:{bddl.stem}",
                "asset_manifest_id": manifest_id,
                "suite": suite,
                "perturbation": perturbation,
                "task_index": index,
                "task_name": bddl.stem,
                "problem_folder": suite,
                "bddl_file": bddl_relative,
                "init_states_file": init_relative,
                "instruction": instruction,
                "initial_state_count": count,
                "bddl_sha256": _sha256(bddl),
                "init_states_sha256": _sha256(init),
            }
        )
    if len(rows) != 10:
        raise ValueError(
            f"LIBERO-Pro suite {suite} must contain exactly 10 task rows, found {len(rows)}"
        )
    request = BuildRequest(
        dataset_name=suite,
        dataset_version=dataset_version,
        data_source=(
            f"liberopro://catalog/{LIBEROPRO_SNAPSHOT_PATH.name}/{suite}"
            f"+assets/{LIBEROPRO_HF_REVISION}"
        ),
        revision=LIBEROPRO_SOURCE_REVISION,
        splits=("test",),
        output_root=output_root or default_root(),
        output_format=OutputFormat(output_format),
        if_exists=ExistingPolicy(if_exists),
    )
    return prepare_dataset(
        request,
        _normalizer(suite=suite, output_version=environment_version),
        builder_name=BUILDER_NAME,
        builder_version=BUILDER_VERSION,
        build_options={
            "source_mode": "packaged-harness-task-catalog+published-hf-assets",
            "catalog_sha256": catalog_digest,
            "environment_version": environment_version,
            "hf_revision": LIBEROPRO_HF_REVISION,
            "source_revision": LIBEROPRO_SOURCE_REVISION,
            "suite": suite,
        },
        source_rows={"test": rows},
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-root", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--suite", choices=LIBEROPRO_SUITES)
    mode.add_argument(
        "--prepare-assets",
        action="store_true",
        help="verify downloaded cells and create their input manifest and offline tree metadata",
    )
    parser.add_argument("--output-root", type=Path, default=default_root())
    parser.add_argument("--dataset-version", default="v2")
    parser.add_argument(
        "--format", choices=[item.value for item in OutputFormat], default="parquet"
    )
    args = parser.parse_args(argv)
    if args.prepare_assets:
        print(prepare_assets(asset_root=args.asset_root))
        return 0
    print(
        prepare(
            asset_root=args.asset_root,
            suite=args.suite,
            output_root=args.output_root,
            output_format=args.format,
            dataset_version=args.dataset_version,
        ).root
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
