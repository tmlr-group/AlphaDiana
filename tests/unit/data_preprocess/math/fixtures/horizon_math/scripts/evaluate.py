"""Constructed HorizonMath CLI contract fixture; not an upstream evaluator copy."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm-output", required=True)
    parser.add_argument("--problem-id", required=True)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--required-digits", required=True, type=int)
    parser.add_argument("--data-file", required=True)
    parser.add_argument("--baselines-file", required=True)
    parser.add_argument("--json", action="store_true")
    arguments = parser.parse_args()
    candidate = Path(arguments.llm_output).read_text(encoding="utf-8")
    if not candidate.strip():
        raise ValueError("fixture candidate must not be empty")

    if arguments.problem_id == "numeric_demo":
        result = {
            "problem_index": 0,
            "problem_title": "numeric_demo",
            "success": True,
            "error_type": None,
            "error_message": None,
            "expected_value": "123456789.9876543210123456789",
            "actual_value": "123456789.9876543210123456789",
            "matching_digits": 24,
        }
    elif arguments.problem_id == "best_known_demo":
        result = {
            "problem_id": "best_known_demo",
            "problem_index": 1,
            "problem_title": "best_known_demo",
            "valid": True,
            "validator_message": "valid difference basis",
            "validator_metrics": {"ratio": 2.5, "basis_size": 5},
            "baseline_comparison": {
                "result": "beats_baseline",
                "achieved_value": 2.5,
                "baseline_value": 2.639,
                "direction": "minimize",
                "metric_name": "ratio",
                "improvement_percent": 5.27,
                "notes": None,
            },
            "error_type": None,
            "error_message": None,
        }
    elif arguments.problem_id == "construction_demo":
        result = {
            "problem_id": "construction_demo",
            "problem_index": 2,
            "problem_title": "construction_demo",
            "valid": True,
            "validator_message": "exact identity verified",
            "error_type": None,
            "error_message": None,
        }
    else:
        raise ValueError(f"unknown fixture problem {arguments.problem_id!r}")
    result["credential_forwarded"] = "EXAMPLE_API_KEY" in os.environ
    result["sage_command"] = os.environ.get("SAGE_CMD")
    result["upstream_data_visible_from_cwd"] = Path("data/problems_full.json").exists()
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
