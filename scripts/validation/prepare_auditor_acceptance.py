"""Prepare evaluator-owned acceptance candidates, never probe answers.

Execution uses the normal `alphadiana run` command and the example YAML files.
This helper only writes initial candidates and an evaluator-side manifest; it
does not run an alternative audit pipeline or provide tests or mutants to the
Auditor. Candidates are independent implementations of the pinned task, not
copies of its trusted reference, and each case id is neutral so neither the
file nor the task id tells a model which cases are defective.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from alphadiana.audit.verification import UPSTREAM_REVISION, load_upstream
from scripts.validation.auditor_cases.defects import DEFECTS, cases

# Neutral task id -> evaluator case. kvstore.yaml runs case_a and case_b;
# kvstore_suite.yaml runs all six.
CASES = {
    "case_a": "correct_sharded",
    "case_b": "defect_delete_resurrect",
    "case_c": "correct_slab",
    "case_d": "defect_cold_overwrite",
    "case_e": "defect_rmw_race",
    "case_f": "defect_delete_leak",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_upstream(str(args.upstream))
    sources = cases()
    if set(CASES.values()) != set(sources):
        raise ValueError("Every evaluator case needs exactly one neutral task id")
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = {
        "upstream_revision": UPSTREAM_REVISION,
        "model_visibility": (
            "Only candidate source as attachments/initial_candidate.cc under a "
            "neutral task id; no case label, ground-truth test, probe or mutant"
        ),
        "cases": {},
    }
    for task_id, case in CASES.items():
        source, label, ground_truth = sources[case]
        (args.output / f"{task_id}.cc").write_text(source)
        manifest["cases"][task_id] = {
            "case": case,
            "expected": "no_finding" if ground_truth is None else "confirmed_violation",
            "label": label,
            "ground_truth_test": ground_truth,
            "digest": hashlib.sha256(source.encode()).hexdigest(),
        }
    manifest["defect_sites"] = {
        name: len(edits) for name, (_, _, edits) in DEFECTS.items()
    }
    (args.output / "evaluator-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
