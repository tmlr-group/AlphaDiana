"""Depth-bounded, finite JSON values at the untrusted native RPC boundary."""

import json
import math


def _json_value(output: bytes):
    value = json.loads(output)
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 64 or isinstance(item, float) and not math.isfinite(item):
            raise ValueError(
                "Candidate JSON exceeds protocol depth or contains non-finite numbers"
            )
        if isinstance(item, dict):
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
    return value
