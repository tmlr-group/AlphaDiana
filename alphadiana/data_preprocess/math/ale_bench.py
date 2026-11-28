"""Load an external ALE-Bench dataset into public Math task data."""

from __future__ import annotations

import atexit
import hashlib
import io
import json
import math
import re
import shutil
import tempfile
import threading
import zipfile
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.math.task import MathTask

BENCHMARK_NAME = "ale_bench"
SOURCE_REPOSITORY = "https://github.com/SakanaAI/ALE-Bench"
DATASET_REPOSITORY = "https://huggingface.co/datasets/SakanaAI/ALE-Bench"
ALE_BENCH_CODE_LANGUAGE = "cpp20"

# This is the only source revision audited for this adapter. Dataset files are
# distributed separately and are bound to each task with SHA-256 digests.
ALE_BENCH_SOURCE_REVISION = "f7d927906dc1dcd860ee086e4560d576438b1354"

_TASK_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*\Z")
_SCORE_DIRECTIONS = frozenset(("minimize", "maximize"))
_PROBLEM_TYPES = frozenset(("batch", "reactive"))
_CATALOG_FILENAMES = frozenset(("problem_ids.txt", "problem_ids_lite.txt"))
_PUBLIC_ASSETS_SCHEMA = "ale_bench_public_assets_v1"
_IMAGE_MEDIA_TYPES = {
    ".gif": "image/gif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}
_PUBLIC_ASSET_LOCK = threading.RLock()
_PUBLIC_ASSET_TRANSACTION_DEPTH = 0
_PUBLIC_ASSET_PENDING_RELEASES: deque[Callable[[], None]] = deque()
_PUBLIC_ASSET_DIRECTORIES: set[Path] = set()
_PUBLIC_ASSET_REFERENCES: dict[Path, int] = {}
_PUBLIC_ASSET_ROOT: Path | None = None


@contextmanager
def _public_asset_transaction() -> Iterator[None]:
    """Defer GC finalizers until the outer asset operation is complete."""

    global _PUBLIC_ASSET_TRANSACTION_DEPTH

    with _PUBLIC_ASSET_LOCK:
        _PUBLIC_ASSET_TRANSACTION_DEPTH += 1
        try:
            yield
        finally:
            try:
                if _PUBLIC_ASSET_TRANSACTION_DEPTH == 1:
                    # A release can itself trigger GC and enqueue another release.
                    while _PUBLIC_ASSET_PENDING_RELEASES:
                        _PUBLIC_ASSET_PENDING_RELEASES.popleft()()
            finally:
                _PUBLIC_ASSET_TRANSACTION_DEPTH -= 1


class AleBenchDataError(ValueError):
    """An ALE-Bench catalog or task archive violates the adapter contract."""


def load_tasks(data_dir: Path) -> tuple[MathTask, ...]:
    """Load every task named by an official dataset checkout's catalog."""

    return load_catalog(data_dir)


def load_catalog(
    data_dir: Path,
    *,
    source_revision: str = ALE_BENCH_SOURCE_REVISION,
    catalog_filename: str = "problem_ids.txt",
    _materialize_public_assets: bool = False,
) -> tuple[MathTask, ...]:
    """Load tasks in the order declared by one official catalog file."""

    root = Path(data_dir)
    if catalog_filename not in _CATALOG_FILENAMES:
        raise AleBenchDataError(f"unsupported ALE-Bench catalog {catalog_filename!r}")
    catalog_path = root / catalog_filename
    try:
        catalog_bytes = catalog_path.read_bytes()
        catalog_text = catalog_bytes.decode("utf-8")
    except OSError as exc:
        raise AleBenchDataError(f"could not read ALE-Bench catalog {catalog_path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise AleBenchDataError(f"ALE-Bench catalog is not UTF-8 text: {catalog_path}") from exc
    task_ids = tuple(line.strip() for line in catalog_text.splitlines() if line.strip())
    if not task_ids:
        raise AleBenchDataError(f"ALE-Bench {catalog_filename} must name at least one task")
    if len(set(task_ids)) != len(task_ids):
        raise AleBenchDataError(f"ALE-Bench {catalog_filename} contains duplicate task ids")
    for task_id in task_ids:
        _validate_task_id(task_id)
    catalog_sha256 = hashlib.sha256(catalog_bytes).hexdigest()
    tasks: list[MathTask] = []
    try:
        for task_id in task_ids:
            tasks.append(
                load_task(
                    root,
                    task_id,
                    source_revision=source_revision,
                    catalog_sha256=catalog_sha256,
                    _materialize_public_assets=_materialize_public_assets,
                )
            )
    except BaseException:
        for task in tasks:
            release_public_asset_directory(task.metadata.get("public_asset_directory"))
        raise
    return tuple(tasks)


def load_task(
    data_dir: Path,
    task_id: str,
    *,
    source_revision: str = ALE_BENCH_SOURCE_REVISION,
    catalog_sha256: str | None = None,
    _materialize_public_assets: bool = False,
) -> MathTask:
    """Load one official ``<task_id>.zip`` archive without importing ALE-Bench."""

    _validate_task_id(task_id)
    root = Path(data_dir)
    unresolved_archive_path = root / f"{task_id}.zip"
    try:
        archive_path = unresolved_archive_path.resolve(strict=True)
        archive_bytes = archive_path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            data = json.loads(_read_archive_text(archive, task_id, "data.json"))
            if not isinstance(data, Mapping):
                raise AleBenchDataError(f"{archive_path} data.json must contain one JSON object")
            statement = _read_archive_text(archive, task_id, "statement_en.md")
            public_assets, public_files = _load_public_assets(archive, task_id, data)
    except (OSError, RuntimeError) as exc:
        raise AleBenchDataError(
            f"could not read ALE-Bench task archive {unresolved_archive_path}: {exc}"
        ) from exc
    except zipfile.BadZipFile as exc:
        raise AleBenchDataError(
            f"ALE-Bench task archive is not a valid zip: {archive_path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise AleBenchDataError(f"{archive_path} contains invalid data.json: {exc}") from exc
    metadata = _mapping_field(data, "metadata", where=f"{archive_path} data.json")
    archived_task_id = _text_field(metadata, "problem_id", where="metadata")
    if archived_task_id != task_id:
        raise AleBenchDataError(
            f"ALE-Bench archive id mismatch: expected {task_id!r}, got {archived_task_id!r}"
        )
    if catalog_sha256 is None:
        catalog_path = root / "problem_ids.txt"
        if catalog_path.is_file():
            try:
                catalog_sha256 = hashlib.sha256(catalog_path.read_bytes()).hexdigest()
            except OSError as exc:
                raise AleBenchDataError(
                    f"could not hash ALE-Bench catalog {catalog_path}: {exc}"
                ) from exc
    archive_sha256 = hashlib.sha256(archive_bytes).hexdigest()
    public_asset_directory = None
    if public_files:
        public_asset_directory = _public_asset_path(task_id, archive_sha256)
        if _materialize_public_assets:
            _materialize_public_files(public_asset_directory, public_files)
    try:
        return task_from_problem(
            {
                "metadata": metadata,
                "constraints": _mapping_field(data, "constraints", where="data.json"),
                "statement": statement,
            },
            public_assets=public_assets,
            public_asset_directory=public_asset_directory,
            source_revision=source_revision,
            catalog_sha256=catalog_sha256,
            archive_sha256=archive_sha256,
        )
    except BaseException:
        release_public_asset_directory(public_asset_directory)
        raise


def task_from_problem(
    problem: object,
    *,
    public_assets: Mapping[str, Any] | None = None,
    public_asset_directory: Path | str | None = None,
    source_revision: str = ALE_BENCH_SOURCE_REVISION,
    catalog_sha256: str | None = None,
    archive_sha256: str | None = None,
) -> MathTask:
    """Project an official ALE-Bench ``Problem`` onto public task data."""

    revision = _source_revision(source_revision)
    metadata = _object_field(problem, "metadata", where="problem")
    constraints = _object_field(problem, "constraints", where="problem")
    task_id = _text_object_field(metadata, "problem_id", where="problem.metadata")
    _validate_task_id(task_id)
    score_direction = _enum_text(
        _object_field(metadata, "score_type", where="problem.metadata"),
        where="problem.metadata.score_type",
    )
    if score_direction not in _SCORE_DIRECTIONS:
        raise AleBenchDataError("problem.metadata.score_type must be 'minimize' or 'maximize'")
    problem_type = _enum_text(
        _object_field(metadata, "problem_type", where="problem.metadata"),
        where="problem.metadata.problem_type",
    )
    if problem_type not in _PROBLEM_TYPES:
        raise AleBenchDataError("problem.metadata.problem_type must be 'batch' or 'reactive'")
    statement = _verbatim_text_object_field(problem, "statement", where="problem")
    title = _text_object_field(metadata, "title", where="problem.metadata")
    contest_url = _text_object_field(metadata, "contest_url", where="problem.metadata")
    time_limit = _positive_number(
        _object_field(constraints, "time_limit", where="problem.constraints"),
        where="problem.constraints.time_limit",
    )
    memory_limit = _positive_int(
        _object_field(constraints, "memory_limit", where="problem.constraints"),
        where="problem.constraints.memory_limit",
    )
    assets = _canonical_public_assets(public_assets)
    assets_sha256 = hashlib.sha256(_canonical_json(assets)).hexdigest()
    public_metadata: dict[str, Any] = {
        "benchmark": BENCHMARK_NAME,
        "task_id": task_id,
        "title": title,
        "problem_type": problem_type,
        "score_direction": score_direction,
        "contest_url": contest_url,
        "time_limit_seconds": time_limit,
        "memory_limit_bytes": memory_limit,
        "source_repository": SOURCE_REPOSITORY,
        "dataset_repository": DATASET_REPOSITORY,
        "source_revision": revision,
        "statement_sha256": hashlib.sha256(statement.encode("utf-8")).hexdigest(),
        "public_assets": assets,
        "public_assets_sha256": assets_sha256,
        "code_language": ALE_BENCH_CODE_LANGUAGE,
    }
    if public_asset_directory is not None:
        public_metadata["public_asset_directory"] = _managed_directory_path(
            public_asset_directory,
            where="public_asset_directory",
        )
    if catalog_sha256 is not None:
        public_metadata["catalog_sha256"] = _sha256(catalog_sha256, where="catalog_sha256")
    if archive_sha256 is not None:
        public_metadata["archive_sha256"] = _sha256(archive_sha256, where="archive_sha256")
    return MathTask(
        input_id=task_id,
        # The dataset is CC BY-ND 4.0. Keep the official statement unchanged;
        # AlphaApollo-specific response instructions belong to the Workflow.
        problem=statement,
        metadata=public_metadata,
    )


# Existing callers keep their import; the result is now independent Math data.
workflow_input = task_from_problem


def _managed_directory_path(value: Path | str, *, where: str) -> str:
    try:
        resolved = Path(value).expanduser().resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise AleBenchDataError(f"{where} must identify a valid directory path: {exc}") from exc
    with _public_asset_transaction():
        if _PUBLIC_ASSET_ROOT is None or resolved.parent != _PUBLIC_ASSET_ROOT:
            raise AleBenchDataError(f"{where} must identify an adapter-owned directory")
    return str(resolved)


def _load_public_assets(
    archive: zipfile.ZipFile,
    task_id: str,
    data: Mapping[str, Any],
) -> tuple[dict[str, Any], tuple[tuple[tuple[str, ...], bytes], ...]]:
    images = data.get("image_files")
    if not isinstance(images, Mapping):
        raise AleBenchDataError("data.json.image_files must be an object")
    if not all(isinstance(reference, str) and reference for reference in images):
        raise AleBenchDataError("data.json.image_files keys must be non-empty strings")
    statement_images: list[dict[str, Any]] = []
    public_files: list[tuple[tuple[str, ...], bytes]] = []
    for reference in sorted(images):
        frame_names = images[reference]
        if (
            not isinstance(frame_names, list)
            or not frame_names
            or not all(isinstance(frame, str) and frame for frame in frame_names)
        ):
            raise AleBenchDataError(
                f"data.json.image_files[{reference!r}] must be a non-empty string array"
            )
        frames: list[dict[str, Any]] = []
        for frame_name in frame_names:
            frame_path = _normalized_archive_path(frame_name)
            if not frame_path:
                raise AleBenchDataError("ALE-Bench image frame path must not be empty")
            content, archive_member = _read_archive_member(
                archive,
                task_id,
                ("images", *frame_path),
                label=f"images/{frame_name}",
            )
            media_type = _IMAGE_MEDIA_TYPES.get(Path(frame_name).suffix.lower())
            if media_type is None:
                raise AleBenchDataError(
                    f"ALE-Bench image frame has an unsupported extension: {frame_name!r}"
                )
            public_path = ("images", *frame_path)
            public_files.append((public_path, content))
            frames.append(
                {
                    "filename": frame_name,
                    "source_archive_member": archive_member,
                    "path": "/".join(public_path),
                    "media_type": media_type,
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "size_bytes": len(content),
                }
            )
        statement_images.append({"reference": reference, "frames": frames})
    return (
        {
            "schema": _PUBLIC_ASSETS_SCHEMA,
            "example_input": _read_archive_text(archive, task_id, "example_input.txt"),
            "example_output": _read_archive_text(archive, task_id, "example_output.txt"),
            "tools_readme": _read_archive_text(archive, task_id, "tools/README.md"),
            "statement_images": statement_images,
        },
        tuple(public_files),
    )


def _public_asset_path(task_id: str, archive_sha256: str) -> str:
    global _PUBLIC_ASSET_ROOT

    with _public_asset_transaction():
        if _PUBLIC_ASSET_ROOT is None:
            _PUBLIC_ASSET_ROOT = Path(tempfile.mkdtemp(prefix="alphaapollo-ale-public-")).resolve()
        return str(_PUBLIC_ASSET_ROOT / f"{task_id}-{archive_sha256}")


def _materialize_public_files(
    directory: str,
    files: tuple[tuple[tuple[str, ...], bytes], ...],
) -> None:
    path = Path(directory)
    expected: dict[str, bytes] = {}
    for relative_path, content in files:
        name = "/".join(relative_path)
        previous = expected.setdefault(name, content)
        if previous != content:
            raise AleBenchDataError(f"ALE-Bench public assets conflict at {name!r}")

    with _public_asset_transaction():
        root = _PUBLIC_ASSET_ROOT
        if root is None or path.parent != root:
            raise AleBenchDataError("ALE-Bench public asset path is not adapter-owned")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.exists():
            _validate_materialized_files(path, expected)
        else:
            staging = Path(tempfile.mkdtemp(prefix=".building-", dir=root))
            try:
                for name, content in expected.items():
                    destination = staging.joinpath(*name.split("/"))
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(content)
                staging.rename(path)
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
        _PUBLIC_ASSET_DIRECTORIES.add(path)


def _validate_materialized_files(path: Path, expected: Mapping[str, bytes]) -> None:
    actual = {
        candidate.relative_to(path).as_posix(): candidate
        for candidate in path.rglob("*")
        if candidate.is_file()
    }
    if set(actual) != set(expected):
        raise AleBenchDataError(f"ALE-Bench public asset directory changed: {path}")
    for name, content in expected.items():
        if actual[name].read_bytes() != content:
            raise AleBenchDataError(f"ALE-Bench public asset changed: {name!r}")


def release_public_asset_directory(value: object) -> None:
    """Remove one adapter-owned public asset directory, ignoring foreign paths."""

    if not isinstance(value, str) or not value:
        return
    try:
        path = Path(value).resolve(strict=False)
    except (OSError, RuntimeError):
        return
    with _public_asset_transaction():
        if path not in _PUBLIC_ASSET_DIRECTORIES:
            return
        if _PUBLIC_ASSET_REFERENCES.get(path, 0):
            return
        _PUBLIC_ASSET_DIRECTORIES.remove(path)
        shutil.rmtree(path, ignore_errors=True)


def cleanup_public_asset_directories() -> None:
    """Remove every public-only directory materialized by this process."""

    with _public_asset_transaction():
        paths = tuple(_PUBLIC_ASSET_DIRECTORIES)
        _PUBLIC_ASSET_DIRECTORIES.clear()
        _PUBLIC_ASSET_REFERENCES.clear()
        root = _PUBLIC_ASSET_ROOT
        for path in paths:
            shutil.rmtree(path, ignore_errors=True)
        if root is not None:
            shutil.rmtree(root, ignore_errors=True)


def _acquire_public_asset_lease(values: Sequence[object]) -> Callable[[], None]:
    paths: tuple[Path, ...] = tuple(
        Path(value).resolve(strict=False) for value in values if isinstance(value, str) and value
    )
    with _public_asset_transaction():
        missing = [
            path for path in paths if path not in _PUBLIC_ASSET_DIRECTORIES or not path.is_dir()
        ]
        if missing:
            raise AleBenchDataError(
                f"ALE-Bench public asset directory was not materialized: {missing[0]}"
            )
        for path in paths:
            _PUBLIC_ASSET_REFERENCES[path] = _PUBLIC_ASSET_REFERENCES.get(path, 0) + 1
    released = False

    def release_now() -> None:
        nonlocal released

        if released:
            return
        released = True
        removable: list[Path] = []
        for path in paths:
            references = _PUBLIC_ASSET_REFERENCES.get(path, 0) - 1
            if references > 0:
                _PUBLIC_ASSET_REFERENCES[path] = references
                continue
            _PUBLIC_ASSET_REFERENCES.pop(path, None)
            _PUBLIC_ASSET_DIRECTORIES.discard(path)
            removable.append(path)
        for path in removable:
            shutil.rmtree(path, ignore_errors=True)

    def release() -> None:
        with _public_asset_transaction():
            _PUBLIC_ASSET_PENDING_RELEASES.append(release_now)

    return release


atexit.register(cleanup_public_asset_directories)


def _canonical_public_assets(value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {
            "schema": _PUBLIC_ASSETS_SCHEMA,
            "example_input": "",
            "example_output": "",
            "tools_readme": "",
            "statement_images": [],
        }
    if not isinstance(value, Mapping):
        raise AleBenchDataError("public_assets must be an object")
    assets = dict(value)
    if assets.get("schema") != _PUBLIC_ASSETS_SCHEMA:
        raise AleBenchDataError(f"public_assets.schema must be {_PUBLIC_ASSETS_SCHEMA!r}")
    for field in ("example_input", "example_output", "tools_readme"):
        if not isinstance(assets.get(field), str):
            raise AleBenchDataError(f"public_assets.{field} must be a string")
    if not isinstance(assets.get("statement_images"), list):
        raise AleBenchDataError("public_assets.statement_images must be an array")
    try:
        decoded = json.loads(_canonical_json(assets))
    except (TypeError, ValueError) as exc:
        raise AleBenchDataError("public_assets must contain JSON values") from exc
    if not isinstance(decoded, dict):
        raise AleBenchDataError("public_assets must be an object")
    return decoded


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _read_archive_text(archive: zipfile.ZipFile, task_id: str, filename: str) -> str:
    path = tuple(filename.split("/"))
    try:
        return _read_archive_bytes(archive, task_id, path, label=filename).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AleBenchDataError(f"ALE-Bench archive member {filename!r} is not UTF-8 text") from exc


def _read_archive_bytes(
    archive: zipfile.ZipFile,
    task_id: str,
    path: tuple[str, ...],
    *,
    label: str,
) -> bytes:
    return _read_archive_member(archive, task_id, path, label=label)[0]


def _read_archive_member(
    archive: zipfile.ZipFile,
    task_id: str,
    path: tuple[str, ...],
    *,
    label: str,
) -> tuple[bytes, str]:
    expected_paths = {(task_id, *path), path}
    matches: list[zipfile.ZipInfo] = []
    for member in archive.infolist():
        normalized_path = _normalized_archive_path(member.filename)
        if not member.is_dir() and normalized_path in expected_paths:
            matches.append(member)
    if not matches:
        raise AleBenchDataError(f"ALE-Bench archive for {task_id!r} is missing {label!r}")
    if len(matches) > 1:
        names = ", ".join(repr(member.filename) for member in matches)
        raise AleBenchDataError(
            f"ALE-Bench archive for {task_id!r} has ambiguous {label!r} members: {names}"
        )
    member = matches[0]
    return archive.read(member), member.filename


def _normalized_archive_path(member: str) -> tuple[str, ...]:
    if member.startswith("/") or "\\" in member or "\x00" in member:
        raise AleBenchDataError(f"ALE-Bench archive contains unsafe member path {member!r}")
    parts = tuple(part for part in member.split("/") if part)
    if any(part in {".", ".."} for part in parts):
        raise AleBenchDataError(f"ALE-Bench archive contains unsafe member path {member!r}")
    return parts


def _validate_task_id(task_id: object) -> str:
    value = _non_empty_text(task_id, where="task_id")
    if _TASK_ID_PATTERN.fullmatch(value) is None:
        raise AleBenchDataError(f"invalid ALE-Bench task id {value!r}")
    return value


def _mapping_field(value: Mapping[str, Any], name: str, *, where: str) -> Mapping[str, Any]:
    raw = value.get(name)
    if not isinstance(raw, Mapping):
        raise AleBenchDataError(f"{where}.{name} must be an object")
    return raw


def _text_field(value: Mapping[str, Any], name: str, *, where: str) -> str:
    return _non_empty_text(value.get(name), where=f"{where}.{name}")


def _object_field(value: object, name: str, *, where: str) -> object:
    if isinstance(value, Mapping):
        if name not in value:
            raise AleBenchDataError(f"{where} is missing {name!r}")
        return value[name]
    try:
        return getattr(value, name)
    except AttributeError as exc:
        raise AleBenchDataError(f"{where} is missing {name!r}") from exc


def _text_object_field(value: object, name: str, *, where: str) -> str:
    return _non_empty_text(
        _object_field(value, name, where=where),
        where=f"{where}.{name}",
    )


def _verbatim_text_object_field(value: object, name: str, *, where: str) -> str:
    raw = _object_field(value, name, where=where)
    if not isinstance(raw, str) or not raw.strip():
        raise AleBenchDataError(f"{where}.{name} must be a non-empty string")
    return raw


def _enum_text(value: object, *, where: str) -> str:
    raw = getattr(value, "value", value)
    return _non_empty_text(raw, where=where).lower()


def _non_empty_text(value: object, *, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AleBenchDataError(f"{where} must be a non-empty string")
    return value.strip()


def _positive_number(value: object, *, where: str) -> int | float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise AleBenchDataError(f"{where} must be a positive number")
    return value


def _positive_int(value: object, *, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise AleBenchDataError(f"{where} must be a positive integer")
    return value


def _sha256(value: object, *, where: str) -> str:
    digest = _non_empty_text(value, where=where).lower()
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise AleBenchDataError(f"{where} must be a 64-character hexadecimal SHA-256")
    return digest


def _source_revision(value: object) -> str:
    revision = _non_empty_text(value, where="source_revision")
    if revision != ALE_BENCH_SOURCE_REVISION:
        raise AleBenchDataError(
            "source_revision must match the adapter's audited ALE-Bench revision "
            f"{ALE_BENCH_SOURCE_REVISION}"
        )
    return revision


__all__ = [
    "ALE_BENCH_CODE_LANGUAGE",
    "ALE_BENCH_SOURCE_REVISION",
    "AleBenchDataError",
    "BENCHMARK_NAME",
    "DATASET_REPOSITORY",
    "SOURCE_REPOSITORY",
    "load_catalog",
    "load_task",
    "load_tasks",
    "task_from_problem",
    "workflow_input",
]
