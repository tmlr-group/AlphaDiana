"""Keep generated paper outputs separate from archived data and figures."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ARCHIVE_ROOT = Path(__file__).resolve().parent


def prepare_output_dir(path: str | Path, *, data_dir: Path | None = None) -> Path:
    """Claim an empty output directory; refuse any path overlapping the archive."""
    target = Path(path).expanduser().resolve()
    archive = ARCHIVE_ROOT.resolve()
    protected = (archive / "data", archive / "figures")
    if (
        target == archive
        or target in archive.parents
        or any(
            target == p or p in target.parents or target in p.parents for p in protected
        )
    ):
        raise ValueError(f"Output overlaps archived paper inputs: {target}")
    if data_dir is not None:
        if not data_dir.is_dir():
            raise FileNotFoundError(f"Missing input data directory: {data_dir}")
        source = data_dir.expanduser().resolve()
        if target == source or source in target.parents or target in source.parents:
            raise ValueError(f"Input and output directories overlap: {target}")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"Output must be an empty directory: {target}")
    target.mkdir(parents=True, exist_ok=True)
    provenance = {"input_data_dir": str(data_dir.resolve()) if data_dir else None}
    if data_dir is not None:
        provenance["input_csv_sha256"] = {
            str(p.relative_to(data_dir)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(data_dir.glob("*.csv"))
            if p.is_file()
        }
    (target / "input-provenance.json").write_text(
        json.dumps(provenance, indent=2) + "\n"
    )
    return target


def output_arguments(argv=None, *, description: str, data: bool = False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--output-dir", type=Path, required=True)
    if data:
        parser.add_argument("--data-dir", type=Path, default=ARCHIVE_ROOT / "data")
    args = parser.parse_args(argv)
    args.output_dir = prepare_output_dir(
        args.output_dir, data_dir=getattr(args, "data_dir", None)
    )
    return args
