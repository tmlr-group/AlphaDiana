"""Bounded reads and comparisons of the same public inspection projection."""

import base64
import hashlib

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict, public_record, resolve


class PayloadReader:
    def __init__(self, root, *, mask):
        self.root, self.mask = root, mask

    def payload(self, source, path):
        if not isinstance(path, list) or not 1 <= len(path) <= 32:
            raise ValueError("Payload requires a bounded public JSON path")
        value = public_record(
            source, resolve(self.root, source), detail=True, mask=self.mask
        )
        for key in path:
            if (
                isinstance(value, dict)
                and isinstance(key, str)
                and key in value
                or isinstance(value, list)
                and type(key) is int
                and 0 <= key < len(value)
            ):
                value = value[key]
            else:
                raise ValueError("Payload path is unavailable in the public projection")
        raw = (value if isinstance(value, str) else contracts.canonical(value)).encode()
        return raw

    def read(self, *, source, path, offset=0, limit=65536, expected_sha256=None):
        if (
            type(offset) is not int
            or offset < 0
            or type(limit) is not int
            or not 1 <= limit <= 65536
        ):
            raise ValueError(
                "Payload reads require a nonnegative byte offset and 1–65536 bytes"
            )
        raw = self.payload(source, path)
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and expected_sha256 != digest:
            raise ReviewConflict("Public payload changed; restart its read")
        if offset > len(raw):
            raise ValueError("Payload offset exceeds its length")
        page = raw[offset : offset + limit]
        return {
            "source": source,
            "path": path,
            "sha256": digest,
            "bytes": len(raw),
            "offset": offset,
            "next_offset": offset + len(page)
            if offset + len(page) < len(raw)
            else None,
            "data_base64": base64.b64encode(page).decode(),
            "projection": "public",
        }

    def compare(self, *, left, right):
        if any(
            not isinstance(item, dict) or set(item) != {"source", "path"}
            for item in (left, right)
        ):
            raise ValueError(
                "Comparison requires two source-bound public payload paths"
            )
        first, second = self.payload(**left), self.payload(**right)
        common = min(len(first), len(second))
        different = next(
            (i for i in range(common) if first[i] != second[i]),
            common if len(first) != len(second) else None,
        )
        start = max(0, (different or 0) - 128)
        return {
            "equal": first == second,
            "first_different_byte": different,
            "preview": {
                "from_byte": start,
                "left": first[start : start + 512].decode(errors="replace"),
                "right": second[start : start + 512].decode(errors="replace"),
                "limit_bytes": 512,
            },
            "left": {
                **left,
                "bytes": len(first),
                "sha256": hashlib.sha256(first).hexdigest(),
            },
            "right": {
                **right,
                "bytes": len(second),
                "sha256": hashlib.sha256(second).hexdigest(),
            },
        }
