"""Fixed exported-task evaluator protocol; requires no Alpha application."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ._evaluation import evaluate_files

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--task", required=True, choices=["non_obtuse_mesh", "robot_routing"]
    )
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    report = evaluate_files(args.task, args.cases, args.program, args.report)
    print(json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    main()
