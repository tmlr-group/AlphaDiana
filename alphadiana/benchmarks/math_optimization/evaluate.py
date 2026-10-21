"""Bounded candidate execution and raw-metric reports inside a task container.

This module is also copied into exported task packs; it needs no Diana runtime.
Use grade() to score a saved JSON submission without executing candidate code.
"""

from __future__ import annotations
import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

VERSION = "math-optimization-v1"
TIMEOUT_SECONDS = 240
OUTPUT_BYTES = 16 * 1024 * 1024


def loads(text: str):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def nonfinite(value):
        raise ValueError(f"non-finite JSON number: {value}")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=nonfinite)


def grade(task: str, case: dict, submission: dict) -> dict:
    if task == "non_obtuse_mesh":
        from .mesh import measure
    elif task == "robot_routing":
        from .routing import measure
    else:
        raise ValueError(f"unknown task: {task}")
    try:
        metrics, completed = measure(case, submission)
        if not all(math.isfinite(value) for value in metrics.values()):
            raise ValueError("non-finite measurement")
    except ValueError as exc:
        return {
            "case_id": case["id"],
            "valid": False,
            "completed": False,
            "metrics": None,
            "error": str(exc),
        }
    return {
        "case_id": case["id"],
        "valid": True,
        "completed": completed,
        "metrics": metrics,
        "error": None,
    }


def _limits():
    import resource

    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_BYTES, OUTPUT_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT_SECONDS, TIMEOUT_SECONDS + 1))
    # Linux task containers enforce a per-candidate address-space bound.
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3, 4 * 1024**3))


def run_candidate(source: bytes, case: dict) -> dict:
    """One fresh subprocess per case; no historical-best mixing across programs."""
    with tempfile.TemporaryDirectory(prefix="math-candidate-") as directory:
        work = Path(directory)
        (work / "solver.py").write_bytes(source)
        # This also supports local inspection of the exact current case.
        (work / "problem.json").write_text(json.dumps(case))
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": directory,
            "TMPDIR": directory,
            "PYTHONHASHSEED": "0",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
        }
        with (
            (work / "stdout").open("w+b") as stdout,
            (work / "stderr").open("w+b") as stderr,
        ):
            process = subprocess.Popen(
                [sys.executable, "-I", "solver.py"],
                cwd=work,
                stdin=subprocess.PIPE,
                stdout=stdout,
                stderr=stderr,
                env=env,
                start_new_session=True,
                preexec_fn=_limits,
            )
            try:
                process.communicate(json.dumps(case).encode(), timeout=TIMEOUT_SECONDS)
                if process.returncode != 0:
                    raise ValueError(f"candidate exited with code {process.returncode}")
                stdout.seek(0)
                raw = stdout.read(OUTPUT_BYTES + 1)
                if len(raw) > OUTPUT_BYTES:
                    raise ValueError("candidate output exceeds limit")
                return loads(raw.decode("utf-8"))
            except subprocess.TimeoutExpired as exc:
                raise ValueError("candidate timeout") from exc
            finally:
                # Includes ordinary descendants that outlive the initial process.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()


def evaluate(task: str, cases: list[dict], program: Path) -> dict:
    # Snapshot once: every case must evaluate the same submitted program.
    try:
        source = program.read_bytes()
        source_error = None
    except OSError as exc:
        source, source_error = b"", str(exc)
    results = []
    for case in cases:
        try:
            if source_error:
                raise ValueError(source_error)
            result = grade(task, case, run_candidate(source, case))
        except (ValueError, OSError, UnicodeError) as exc:
            result = {
                "case_id": case["id"],
                "valid": False,
                "completed": False,
                "metrics": None,
                "error": str(exc),
            }
        results.append(result)
    return {
        "schema_version": VERSION,
        "task": task,
        "cases": results,
        "completed": bool(results) and all(r["completed"] for r in results),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--task", required=True, choices=["non_obtuse_mesh", "robot_routing"]
    )
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    cases = loads(args.cases.read_text())
    if not isinstance(cases, list) or not cases:
        raise ValueError("case set must be non-empty")
    report = evaluate(args.task, cases, args.program)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    print(json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    main()
