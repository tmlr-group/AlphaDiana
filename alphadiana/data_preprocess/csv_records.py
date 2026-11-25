"""Strict CSV source parsing shared by dataset adapters.

Prepared-artifact I/O stays separate: it also belongs to frozen scientific code
bundles whose identity must not change for an unrelated source format.
"""

from __future__ import annotations

import csv
import io


def parse_csv_records(text: str) -> list[dict[str, str]]:
    """Reject lossy headers/rows while preserving quoted and empty cell values."""
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    headers = next(reader, None)
    if not headers or any(not name.strip() for name in headers):
        raise ValueError("CSV headers must be nonempty")
    if len(set(headers)) != len(headers):
        raise ValueError("CSV headers must be unique")
    rows = []
    for values in reader:
        if not values:
            continue
        if len(values) != len(headers):
            raise ValueError(f"CSV row {reader.line_num} does not match headers")
        rows.append(dict(zip(headers, values, strict=True)))
    return rows
