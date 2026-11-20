"""Approved Bio input contents, compared without cryptographic fingerprints."""

from __future__ import annotations

import json
import math
import os
import shutil
import stat
import struct
import tempfile
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(min_length=1)]

APOLLO_CAPTURE_MAX_BYTES = 128 * 1024**2
APOLLO_EPISODE_MAX_BYTES = 8 * 1024**2


def read_json_values(payload: bytes):
    def reject_constant(value):
        raise ValueError("nonfinite JSON constant")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON member: " + key)
            result[key] = value
        return result

    try:
        return json.loads(
            payload,
            parse_int=Decimal,
            parse_float=Decimal,
            parse_constant=reject_constant,
            object_pairs_hook=unique_object,
        )
    except (RecursionError, InvalidOperation) as exc:
        raise ValueError("invalid JSON evidence") from exc


def same_json_values(left, right):
    pending = [(left, right)]
    while pending:
        first, second = pending.pop()
        if type(first) is not type(second):
            return False
        if isinstance(first, dict):
            if first.keys() != second.keys():
                return False
            pending.extend((first[key], second[key]) for key in first)
        elif isinstance(first, list):
            if len(first) != len(second):
                return False
            pending.extend(zip(first, second))
        elif isinstance(first, Decimal) and first == second == 0:
            if first.is_signed() != second.is_signed():
                return False
        elif first != second:
            return False
    return True


def same_runtime_json_values(left, right):
    """Compare decoded inference JSON without conflating booleans and numbers."""
    pending = [(left, right)]
    while pending:
        first, second = pending.pop()
        if type(first) in (int, float) and type(second) in (int, float):
            if not math.isfinite(first) or not math.isfinite(second) or first != second:
                return False
            if first == second == 0 and math.copysign(1, first) != math.copysign(
                1, second
            ):
                return False
        elif type(first) is not type(second):
            return False
        elif isinstance(first, dict):
            if first.keys() != second.keys():
                return False
            pending.extend((first[key], second[key]) for key in first)
        elif isinstance(first, list):
            if len(first) != len(second):
                return False
            pending.extend(zip(first, second))
        elif first != second:
            return False
    return True


def require_json_values(payload: bytes, expected) -> None:
    """Compare bytes with an exact tree previously decoded by read_json_values."""
    if not same_json_values(read_json_values(payload), expected):
        raise ValueError("JSON content differs from its approved reference")


def require_json_content(payload: bytes, expected: object) -> None:
    """Check an actual JSON document against independently captured values."""
    reference = json.dumps(expected, allow_nan=False).encode()
    if not same_json_values(read_json_values(payload), read_json_values(reference)):
        raise ValueError("JSON content differs from its approved reference")


def _check_zip_directory(stream) -> None:
    """Bound the directory before ZipFile allocates one object per member."""
    stream.seek(0, 2)
    total = stream.tell()
    start = max(0, total - 65557)
    stream.seek(start)
    tail = stream.read(65557)
    index = tail.rfind(b"PK\x05\x06")
    end = start + index
    if index < 0 or index + 22 > len(tail):
        raise ValueError("invalid NPZ directory")
    _, disk, directory_disk, on_disk, count, size, offset, comment = struct.unpack_from(
        "<4s4H2LH", tail, index
    )
    if (
        disk != 0
        or directory_disk != 0
        or count != on_disk
        or count > 64
        or size > 1024**2
        or offset + size != end
        or end + 22 + comment != total
    ):
        raise ValueError("NPZ directory exceeds its member or byte budget")
    if end >= 20:
        stream.seek(end - 20)
        if stream.read(4) == b"PK\x06\x07":
            raise ValueError("unsupported ZIP64 directory")
    stream.seek(offset)
    directory = stream.read(size)
    cursor = 0
    for _ in range(count):
        if cursor + 46 > size or directory[cursor : cursor + 4] != b"PK\x01\x02":
            raise ValueError("invalid NPZ directory member")
        name, extra, member_comment = struct.unpack_from("<3H", directory, cursor + 28)
        cursor += 46 + name + extra + member_comment
    if cursor != size:
        raise ValueError("NPZ directory member count or size changed")
    stream.seek(0)


def _check_npy_header(stream, size, np):
    version = np.lib.format.read_magic(stream)
    readers = {
        (1, 0): (2, "<H", np.lib.format.read_array_header_1_0),
        (2, 0): (4, "<I", np.lib.format.read_array_header_2_0),
    }
    if version not in readers:
        raise ValueError("unsupported array evidence encoding")
    width, encoding, reader = readers[version]
    prefix = stream.read(width)
    if len(prefix) != width:
        raise ValueError("truncated array header length")
    length = struct.unpack(encoding, prefix)[0]
    if length > 10000 or length > size - stream.tell():
        raise ValueError("array evidence header exceeds its byte budget")
    header = stream.read(length)
    shape, _, dtype = reader(BytesIO(prefix + header))
    if (
        dtype.kind not in "biufUS"
        or any(n < 0 for n in shape)
        or math.prod(shape) * dtype.itemsize != size - stream.tell()
    ):
        raise ValueError("array evidence header, type or payload size is invalid")


def _compare_npz(payload: bytes, reference) -> None:
    import numpy as np

    # A file-backed approval avoids retaining two complete archive byte strings.
    streams = [
        BytesIO(payload),
        BytesIO(reference) if isinstance(reference, bytes) else reference,
    ]
    for stream in streams:
        _check_zip_directory(stream)
        with ZipFile(stream) as archive:
            members = archive.infolist()
            member_names = {member.filename for member in members}
            if (
                len(members) > 64
                or len(member_names) != len(members)
                or any(not m.filename.endswith(".npy") for m in members)
                or any(
                    m.compress_type not in {ZIP_STORED, ZIP_DEFLATED} or m.flag_bits & 1
                    for m in members
                )
                or any(name[:-4] in member_names for name in member_names)
                or sum(m.file_size for m in members) > 1024**3
            ):
                raise ValueError(
                    "array evidence exceeds its decoded budget or repeats a member"
                )
            for member in members:
                with archive.open(member) as member_stream:
                    _check_npy_header(member_stream, member.file_size, np)
    with ZipFile(streams[0]) as actual, ZipFile(streams[1]) as approved:
        if set(actual.namelist()) != set(approved.namelist()):
            raise ValueError("array evidence keys differ from its approved reference")
        for key in actual.namelist():
            # Decode onto private temporary files, then compare every element in
            # bounded buffers, including arrays with different C/Fortran layout.
            with tempfile.TemporaryDirectory(prefix="alphadiana-npz-") as directory:
                paths = [
                    Path(directory) / "actual.npy",
                    Path(directory) / "approved.npy",
                ]
                for archive, path in zip((actual, approved), paths):
                    with archive.open(key) as source, path.open("wb") as target:
                        shutil.copyfileobj(source, target, length=1024**2)
                left, right = [
                    np.load(path, mmap_mode="r", allow_pickle=False) for path in paths
                ]
                try:
                    if (
                        left.dtype.kind != right.dtype.kind
                        or left.shape != right.shape
                        or (
                            key[:-4] in {"cells", "controls", "values"}
                            and left.dtype.kind not in "iuf"
                        )
                    ):
                        raise ValueError(
                            "array evidence values, types or axes changed: " + key
                        )
                    iterator = np.nditer(
                        [left, right],
                        flags=["external_loop", "buffered", "zerosize_ok"],
                        op_flags=[["readonly"], ["readonly"]],
                        buffersize=65536,
                    )
                    with iterator:
                        for first, second in iterator:
                            if not np.array_equal(first, second):
                                raise ValueError(
                                    "array evidence values, types or axes changed: "
                                    + key
                                )
                            if first.dtype.kind == "f" and not np.isfinite(first).all():
                                raise ValueError(
                                    "array evidence contains nonfinite values: " + key
                                )
                finally:
                    left._mmap.close()
                    right._mmap.close()


class ContentReference(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )
    path: Name
    reference_path: Name
    format: Literal["json", "npz"] = "json"

    def read(self, base: Path, *, max_bytes: int | None = None) -> bytes:
        from alphacore.storage import read_bytes

        path, reference = base / self.path, base / self.reference_path
        if path.samefile(reference):
            raise ValueError("evidence requires an independent approved reference")
        limit = 32 * 1024**2 if self.format == "json" else 1024**3
        if max_bytes is not None:
            if type(max_bytes) is not int or max_bytes < 1:
                raise ValueError("content budget must be a positive integer")
            limit = max_bytes
        payload = read_bytes(path.parent, path.name, limit=limit)
        compare_file_contents(payload, reference, kind=self.format, max_bytes=limit)
        return payload


@contextmanager
def _regular_stream(path: Path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError("approved content must be a regular file")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(descriptor)


def compare_file_contents(payload: bytes, reference: Path, *, kind, max_bytes=None):
    from alphacore.storage import read_bytes

    limit = (
        max_bytes
        if max_bytes is not None
        else (32 * 1024**2 if kind == "json" else 1024**3)
    )
    if kind == "npz":
        with _regular_stream(reference) as stream:
            if os.fstat(stream.fileno()).st_size > limit:
                raise ValueError("approved array evidence exceeds its byte budget")
            _compare_npz(payload, stream)
    else:
        compare_contents(
            payload,
            read_bytes(reference.parent, reference.name, limit=limit),
            kind=kind,
        )


def verify_written_bytes(payload: bytes, path: Path):
    """Read back a publication in fixed-size chunks against the known bytes."""
    with _regular_stream(path) as stream:
        if os.fstat(stream.fileno()).st_size != len(payload):
            raise ValueError("published evidence length changed")
        view = memoryview(payload)
        for offset in range(0, len(payload), 1024**2):
            if stream.read(1024**2) != view[offset : offset + 1024**2]:
                raise ValueError("published evidence values changed")
        if stream.read(1):
            raise ValueError("published evidence grew during verification")


def copy_approved_file(
    path: Path, reference_path: Path, destination: Path, *, limit: int
) -> None:
    """Copy bounded bytes against an independent reference, then check the copy."""
    if type(limit) is not int or limit < 1:
        raise ValueError("content byte budget must be positive")
    if path.samefile(reference_path):
        raise ValueError("content requires an independent approved reference")
    with _regular_stream(path) as source, _regular_stream(reference_path) as reference:
        if os.path.sameopenfile(source.fileno(), reference.fileno()):
            raise ValueError("content requires an independent approved reference")
        size = 0
        with destination.open("xb") as target:
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise ValueError("content exceeds its byte budget")
                if reference.read(len(chunk)) != chunk:
                    raise ValueError("content differs from its approved reference")
                target.write(chunk)
            if reference.read(1):
                raise ValueError("content differs from its approved reference")
        reference.seek(0)
        with destination.open("rb") as copied:
            while chunk := copied.read(1024 * 1024):
                if reference.read(len(chunk)) != chunk:
                    raise ValueError(
                        "copied content differs from its approved reference"
                    )
            if reference.read(1):
                raise ValueError("copied content differs from its approved reference")
    destination.chmod(0o400)


def compare_contents(payload: bytes, approved: bytes, *, kind: str) -> None:
    if kind == "json":
        if not same_json_values(read_json_values(payload), read_json_values(approved)):
            raise ValueError("changed JSON evidence")
    elif kind == "npz":
        _compare_npz(payload, approved)
    else:
        raise ValueError("unsupported approved-content format")
