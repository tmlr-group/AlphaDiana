"""Fixed stdin/stdout entrypoint for one protected PerturbHD evaluator image."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TextIO

from .metrics import evaluate_perturb_hd
from .models import CandidateKey, RankingSubmission

PROTECTED_BUNDLE_PATH = Path("/opt/perturb-hd/evaluator-bundle.json")


def evaluate_request(bundle: object, request: object) -> dict[str, object]:
    """Evaluate complete rankings and return aggregate metrics only."""

    protected = _mapping(bundle, "protected evaluator bundle")
    if set(protected) != {
        "schema_version",
        "unit_id",
        "grading_config_digest",
        "budget",
        "fdr",
        "rows",
    }:
        raise ValueError("protected evaluator bundle has an unexpected schema")
    if protected["schema_version"] != 1 or not isinstance(protected["unit_id"], str):
        raise ValueError("protected evaluator bundle has invalid identity")
    config_digest = protected["grading_config_digest"]
    if (
        not isinstance(config_digest, str)
        or len(config_digest) != 71
        or not config_digest.startswith("sha256:")
        or any(character not in "0123456789abcdef" for character in config_digest[7:])
    ):
        raise ValueError("protected evaluator bundle has invalid grading config identity")
    budget = _fraction(protected["budget"], "budget")
    fdr = _fraction(protected["fdr"], "fdr")
    rows = protected["rows"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("protected evaluator bundle has no rows")
    index: list[CandidateKey] = []
    labels: dict[CandidateKey, bool] = {}
    for value in rows:
        row = _mapping(value, "protected evaluator row")
        if set(row) != {"pert", "pheno", "hit"}:
            raise ValueError("protected evaluator row has an unexpected schema")
        if not isinstance(row["pert"], str) or not isinstance(row["pheno"], str):
            raise TypeError("protected evaluator row identity must be strings")
        if not isinstance(row["hit"], bool):
            raise TypeError("protected evaluator hit must be boolean")
        key = CandidateKey(row["pert"], row["pheno"])
        if key in labels:
            raise ValueError("protected evaluator bundle contains duplicate rows")
        index.append(key)
        labels[key] = row["hit"]

    payload = _mapping(request, "evaluator request")
    if set(payload) != {"schema_version", "submissions"} or payload["schema_version"] != 1:
        raise ValueError("evaluator request has an unexpected schema")
    submissions = _mapping(payload["submissions"], "evaluator submissions")
    if not submissions:
        raise ValueError("evaluator request has no submissions")
    aggregates: dict[str, dict[str, float]] = {}
    for name, raw_rows in submissions.items():
        if not isinstance(name, str) or not name or not isinstance(raw_rows, list):
            raise ValueError("evaluator submission is malformed")
        submission = RankingSubmission.validate(raw_rows, index)
        aggregates[name] = evaluate_perturb_hd(
            submission,
            labels,
            budget=budget,
            fdr=fdr,
            tie_permutations=100,
            seed=0,
        ).to_wire()
    return {"schema_version": 1, "aggregates": aggregates}


def main(
    *,
    bundle_path: Path = PROTECTED_BUNDLE_PATH,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
) -> int:
    """Run the protected evaluator without exposing error details."""

    try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        request = json.load(stdin)
        result = evaluate_request(bundle, request)
        json.dump(result, stdout, allow_nan=False, separators=(",", ":"), sort_keys=True)
        stdout.write("\n")
        return 0
    except Exception:
        return 1


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise TypeError(f"{label} must be an object")
    return value


def _fraction(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{label} must be numeric")
    result = float(value)
    if not 0 <= result <= 1:
        raise ValueError(f"{label} must be in [0, 1]")
    return result


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["PROTECTED_BUNDLE_PATH", "evaluate_request", "main"]
