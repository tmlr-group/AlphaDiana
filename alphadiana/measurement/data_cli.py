"""Build a protected HLE measurement bundle from frozen JSONL exports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .commands import build_dataset_from_files, read_solver_records as _read_solver_records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument(
        "--solver-record",
        required=True,
        action="append",
        metavar="SOURCE=PATH",
        help="repeat for OpenCode, ZeroClaw, and any separately reported supplement",
    )
    parser.add_argument("--calibration-ids", required=True, type=Path)
    parser.add_argument("--holdout-ids", required=True, type=Path)
    parser.add_argument("--dataset-revision", required=True)
    parser.add_argument("--dataset-path", default="skylenage/HLE-Verified")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    sources = []
    for value in args.solver_record:
        source, separator, raw_path = value.partition("=")
        if not separator or not source.strip() or not raw_path.strip():
            parser.error("--solver-record must use SOURCE=PATH")
        sources.append((source.strip(), Path(raw_path)))
    dataset = build_dataset_from_files(
        tasks=args.tasks, solver_records=sources, calibration_ids=args.calibration_ids,
        holdout_ids=args.holdout_ids, dataset_revision=args.dataset_revision,
        dataset_path=args.dataset_path, output=args.output,
    )
    print(
        json.dumps(
            {
                "manifest_digest": dataset.manifest.digest,
                "calibration_samples": len(dataset.calibration_requests),
                "holdout_samples": len(dataset.holdout_requests),
                "dropped_outside_hle": dataset.dropped_outside_hle,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
