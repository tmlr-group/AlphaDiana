"""Check the Lean proof and compare its reference with Diana's sample selector."""

import argparse
import itertools
import json
import shutil
import subprocess
from pathlib import Path

from alphadiana.results import statistics


def main() -> None:
    """Build the proofs, then compare selected key order and attempt identity."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lake", default="lake")
    parser.add_argument("--lean", default="lean")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    project = output / "proof"
    project.mkdir()
    for name in ("lean-toolchain", "lakefile.toml", "LatestAttempt.lean"):
        shutil.copyfile(Path(__file__).with_name(name), project / name)

    build = subprocess.run(
        [args.lake, "build"],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    proof_log = build.stdout + build.stderr
    (output / "proof.log").write_text(proof_log, encoding="utf-8")
    axiom_lines = [
        line for line in proof_log.splitlines() if "depends on axioms:" in line
    ]
    if build.returncode or len(axiom_lines) != 4:
        raise SystemExit(
            f"Lean build failed or omitted proof dependencies. See {output / 'proof.log'}."
        )
    for line in axiom_lines:
        axioms = line.split("depends on axioms: [", 1)[1].rstrip("]").split(", ")
        if set(axioms) - {"propext", "Quot.sound"}:
            raise SystemExit(f"Unexpected proof dependency: {line}")

    sequences = [
        sequence
        for length in range(5)
        for sequence in itertools.product(range(4), repeat=length)
    ]
    keys = [("one", 0), ("one", 1), ("two", 0), ("two", 1)]
    cases = [
        [{"key": key, "ordinal": i} for i, key in enumerate(sequence)]
        for sequence in sequences
    ]
    input_json = json.dumps(cases) + "\n"
    (output / "inputs.json").write_text(input_json, encoding="utf-8")
    process = subprocess.run(
        [args.lean, "--run", "LatestAttempt.lean"],
        cwd=project,
        check=False,
        input=input_json,
        text=True,
        capture_output=True,
        timeout=90,
    )
    (output / "reference.log").write_text(
        process.stdout + process.stderr, encoding="utf-8"
    )
    process.check_returncode()
    expected = json.loads(process.stdout.splitlines()[-1])
    observed = []
    for case in cases:
        records = []
        for row in case:
            task, index = keys[row["key"]]
            records.append(
                {
                    "task_id": task,
                    "sample_index": index,
                    "ordinal": row["ordinal"],
                    "score": float(4 - row["ordinal"]),
                    "correct": True,
                }
            )
        observed.append(
            [
                [key, {"key": key, "ordinal": row["ordinal"]}]
                for row in statistics.latest_samples(records)
                for key in [keys.index((row["task_id"], row["sample_index"]))]
            ]
        )
    for index, (reference, actual) in enumerate(zip(expected, observed, strict=True)):
        if actual != reference:
            raise SystemExit(
                f"Case {sequences[index]!r}: Python {actual!r}, Lean {reference!r}"
            )
    (output / "comparison.json").write_text(
        json.dumps(
            {
                "cases": len(cases),
                "first_seen_order": "passed",
                "last_attempt": "passed",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"Lean proofs checked. Python matched the reference on {len(cases)} sequences."
    )


if __name__ == "__main__":
    main()
