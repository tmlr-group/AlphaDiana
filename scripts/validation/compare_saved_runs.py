"""Compare two installed Diana builds through the same observable operations."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def require_same_value(expected: object, observed: object, field: str) -> None:
    """Require type, value and ordering parity for an observed JSON value."""
    if type(expected) is not type(observed):
        raise ValueError(
            f"{field}: {type(expected).__name__} != {type(observed).__name__}"
        )
    if isinstance(expected, dict):
        if expected.keys() != observed.keys():
            missing = sorted(expected.keys() - observed.keys())
            added = sorted(observed.keys() - expected.keys())
            raise ValueError(f"{field}: missing {missing!r}, added {added!r}")
        for key, value in expected.items():
            require_same_value(value, observed[key], f"{field}.{key}")
    elif isinstance(expected, list):
        if len(expected) != len(observed):
            raise ValueError(f"{field}: {len(expected)} != {len(observed)} items")
        for index, (left, right) in enumerate(zip(expected, observed)):
            require_same_value(left, right, f"{field}[{index}]")
    elif expected != observed:
        raise ValueError(f"{field}: {expected!r} != {observed!r}")


def run_scenario(
    python: Path, directory: Path, scenario: str, inputs: tuple[Path, ...] = ()
) -> dict:
    """Run the installed entry points in an isolated subprocess and keep its logs."""
    directory.mkdir()
    home = directory / "home"
    home.mkdir()
    script = Path(__file__).with_name("migration_scenarios.py").resolve()
    command = [str(python.absolute()), "-I", "-B", str(script), scenario]
    command.extend(str(path.resolve()) for path in inputs)
    env = {name: os.environ[name] for name in ("PATH", "LANG", "LC_ALL") if name in os.environ}
    env.update(HOME=str(home), MPLCONFIGDIR=str(home / "matplotlib"))
    (directory / "command.json").write_text(json.dumps(command), encoding="utf-8")
    with (
        (directory / "stdout.log").open("w", encoding="utf-8") as stdout,
        (directory / "stderr.log").open("w", encoding="utf-8") as stderr,
    ):
        result = subprocess.run(
            command, cwd=directory, env=env, stdout=stdout, stderr=stderr,
            timeout=120, check=False,
        )
    if result.returncode:
        raise ValueError(
            f"{scenario} exited {result.returncode} in {directory}. See stderr.log."
        )
    return json.loads((directory / "observations.json").read_text(encoding="utf-8"))


def compare(base: Path, candidate: Path, output: Path, historical: Path | None) -> None:
    """Compare clean runs, both upgrade directions, and the optional known defect."""
    output = output.resolve()
    output.mkdir(parents=True)
    compare_status = "failed"
    try:
        before = run_scenario(base, output / "base", "migration")
        after = run_scenario(candidate, output / "candidate", "migration")
        if before["installation"]["prefix"] == after["installation"]["prefix"]:
            raise ValueError("The two interpreters must use distinct installations")
        require_same_value(
            before["installation"]["core"], after["installation"]["core"], "core"
        )
        require_same_value(before["behavior"], after["behavior"], "migration")
        database = Path(".research-workspace") / "review.sqlite3"
        for owner, interpreter in (("base", candidate), ("candidate", base)):
            opened = run_scenario(
                interpreter, output / f"reopen_{owner}", "reopen",
                (output / owner / "workspace" / database,),
            )
            require_same_value(
                before["behavior"]["rubrics"], opened["rubrics"], f"reopen_{owner}"
            )

        if historical is not None:
            known = run_scenario(historical, output / "historical", "timeout")
            require_same_value(
                {"score_status": "valid_scored", "score": 0.0, "correct": False},
                known["timeout"],
                "historical_timeout",
            )
            try:
                require_same_value(
                    known["timeout"], after["behavior"]["timeout"], "timeout"
                )
            except ValueError as difference:
                (output / "historical_difference.txt").write_text(
                    str(difference) + "\n", encoding="utf-8"
                )
            else:
                raise ValueError("The historical timeout control did not diverge")
        compare_status = "passed"
    finally:
        receipt = {
            "input": "constructed CPU fixtures",
            "suites": ["saved_results", "core_cli", "core_gui", "sqlite_reopen"],
            "historical_control": historical is not None,
            "status": compare_status,
        }
        (output / "comparison.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
        )


def main() -> int:
    """Run a migration comparison and retain evidence in a fresh output directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-python", type=Path, required=True)
    parser.add_argument("--candidate-python", type=Path, required=True)
    parser.add_argument("--historical-python", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        compare(args.base_python, args.candidate_python, args.output, args.historical_python)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Migration comparison passed. Evidence: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
