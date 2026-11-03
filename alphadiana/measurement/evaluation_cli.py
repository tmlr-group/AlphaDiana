"""Generate the protected Pi-vs-direct calibration report from a completed batch."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .commands import evaluate_from_files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--input-cost-per-million", type=float)
    parser.add_argument("--output-cost-per-million", type=float)
    args = parser.parse_args()
    prices = (args.input_cost_per_million, args.output_cost_per_million)
    if (prices[0] is None) != (prices[1] is None):
        parser.error("input and output prices must be supplied together")
    pricing = None if prices[0] is None else {"input": prices[0], "output": prices[1]}
    report = evaluate_from_files(dataset=args.dataset, results=args.results,
        output=args.output, repeats=args.repeats, pricing_per_million=pricing)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if all(arm["valid"] for arm in report["arms"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
