"""Compare two installed Diana builds through the same observable operations."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile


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
    env = {
        name: os.environ[name]
        for name in ("PATH", "LANG", "LC_ALL")
        if name in os.environ
    }
    plots = home / "matplotlib"
    plots.mkdir()
    # Stabilize SVG metadata and element IDs so the two emitted files can be compared.
    (plots / "matplotlibrc").write_text(
        "svg.hashsalt: diana-migration\n", encoding="utf-8"
    )
    env.update(HOME=str(home), MPLCONFIGDIR=str(plots), SOURCE_DATE_EPOCH="0")
    (directory / "command.json").write_text(json.dumps(command), encoding="utf-8")
    with (
        (directory / "stdout.log").open("w", encoding="utf-8") as stdout,
        (directory / "stderr.log").open("w", encoding="utf-8") as stderr,
    ):
        result = subprocess.run(
            command,
            cwd=directory,
            env=env,
            stdout=stdout,
            stderr=stderr,
            timeout=120,
            check=False,
        )
    if result.returncode:
        raise ValueError(
            f"{scenario} exited {result.returncode} in {directory}. See stderr.log."
        )
    return json.loads((directory / "observations.json").read_text(encoding="utf-8"))


def wheel_package(wheel: Path) -> dict[str, bytes]:
    """Read the Diana package payload from an expected wheel."""
    with ZipFile(wheel) as archive:
        files = {
            entry.filename: archive.read(entry)
            for entry in archive.infolist()
            if entry.filename.startswith("alphadiana/") and not entry.is_dir()
        }
    if "alphadiana/__init__.py" not in files:
        raise ValueError(f"{wheel}: missing Diana package")
    return files


def verify_installed_package(
    installation: dict, expected: dict[str, bytes], label: str
) -> None:
    """Check actual installed file names and bytes against the selected wheel."""
    root = Path(installation["modules"]["alphadiana"]).parent
    paths = {
        path.relative_to(root.parent).as_posix(): path
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.relative_to(root).parts
    }
    if paths.keys() != expected.keys():
        missing = sorted(expected.keys() - paths.keys())
        extra = sorted(paths.keys() - expected.keys())
        raise ValueError(
            f"{label} wheel mismatch: missing {missing!r}, extra {extra!r}"
        )
    for name, content in expected.items():
        if paths[name].read_bytes() != content:
            raise ValueError(
                f"{label} wheel mismatch: installed bytes differ at {name}"
            )


def compare(
    base: Path,
    candidate: Path,
    output: Path,
    historical: Path | None,
    *,
    base_wheel: Path | None = None,
    candidate_wheel: Path | None = None,
    historical_wheel: Path | None = None,
) -> None:
    """Compare clean runs, both upgrade directions, and the optional known defect."""
    if (base_wheel is None) != (candidate_wheel is None):
        raise ValueError("Pass --base-wheel and --candidate-wheel together")
    if historical_wheel is not None and historical is None:
        raise ValueError("--historical-wheel requires --historical-python")
    output = output.resolve()
    output.mkdir(parents=True)
    compare_status = "failed"
    try:
        base_package = wheel_package(base_wheel) if base_wheel else None
        candidate_package = wheel_package(candidate_wheel) if candidate_wheel else None
        if base_package is not None and base_package == candidate_package:
            raise ValueError(
                "Specify different Diana wheel payloads for migration validation"
            )
        before = run_scenario(base, output / "base", "migration")
        if base_package is not None:
            verify_installed_package(before["installation"], base_package, "base")
        after = run_scenario(candidate, output / "candidate", "migration")
        if candidate_package is not None:
            verify_installed_package(
                after["installation"], candidate_package, "candidate"
            )
        if before["installation"]["prefix"] == after["installation"]["prefix"]:
            raise ValueError("The two interpreters must use distinct installations")
        require_same_value(
            before["installation"]["core"], after["installation"]["core"], "core"
        )
        require_same_value(before["behavior"], after["behavior"], "migration")
        for name in before["behavior"]["rescore"]["export"]["files"]:
            left = output / "base" / "report" / name
            right = output / "candidate" / "report" / name
            if left.read_bytes() != right.read_bytes():
                raise ValueError(f"report.{name}: exported figure bytes differ")

        wrong_input = run_scenario(
            candidate,
            output / "same_score",
            "same_score",
            (output / "candidate" / "source.jsonl",),
        )
        actual_rows = before["behavior"]["rescore"]["source"]
        actual_scores = [row["score"] for row in actual_rows]
        require_same_value(
            actual_scores, [row["score"] for row in wrong_input["records"]], "scores"
        )
        try:
            require_same_value(actual_rows, wrong_input["records"], "source")
        except ValueError as difference:
            if not str(difference).startswith("source[0].task_id:"):
                raise
            (output / "same_score_difference.txt").write_text(
                str(difference) + "\n", encoding="utf-8"
            )
        else:
            raise ValueError(
                "The same-score artifact control did not detect a different task"
            )

        database = Path(".research-workspace") / "review.sqlite3"
        for owner, interpreter in (("base", candidate), ("candidate", base)):
            opened = run_scenario(
                interpreter,
                output / f"reopen_{owner}",
                "reopen",
                (output / owner / "workspace" / database,),
            )
            require_same_value(
                before["behavior"]["rubrics"], opened["rubrics"], f"reopen_{owner}"
            )

        if historical is not None:
            known = run_scenario(historical, output / "historical", "timeout")
            if historical_wheel is not None:
                verify_installed_package(
                    known["installation"], wheel_package(historical_wheel), "historical"
                )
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
            "wheels": {
                "base": str(base_wheel.resolve()) if base_wheel else None,
                "candidate": str(candidate_wheel.resolve())
                if candidate_wheel
                else None,
                "historical": str(historical_wheel.resolve())
                if historical_wheel
                else None,
            },
            "status": compare_status,
        }
        (output / "comparison.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
        )


def main() -> int:
    """Run a migration comparison and retain evidence in a fresh output directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-python", type=Path, required=True)
    parser.add_argument("--base-wheel", type=Path)
    parser.add_argument("--candidate-python", type=Path, required=True)
    parser.add_argument("--candidate-wheel", type=Path)
    parser.add_argument("--historical-python", type=Path)
    parser.add_argument("--historical-wheel", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        compare(
            args.base_python,
            args.candidate_python,
            args.output,
            args.historical_python,
            base_wheel=args.base_wheel,
            candidate_wheel=args.candidate_wheel,
            historical_wheel=args.historical_wheel,
        )
    except (
        OSError,
        ValueError,
        KeyError,
        BadZipFile,
        subprocess.TimeoutExpired,
    ) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Migration comparison passed. Evidence: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
