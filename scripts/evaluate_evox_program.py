"""Evaluate an existing Python submission through Diana, without any model call.

Run from an installed checkout. Original evaluator assets stay pinned outside
this repository; submitted code executes only in the native candidate sandbox.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import uuid4

import alphadiana as ad
from alphadiana.engine.components import register_agent
from alphadiana.harness.base import Agent, AgentResponse


@register_agent("saved_python_program")
class SavedPythonProgram(Agent):
    """Return the caller's saved source unchanged; this is not a model harness."""

    name = "saved_python_program"

    def setup(self, config):
        path = Path(config["source"]).expanduser().resolve(strict=True)
        if not path.is_file() or path.stat().st_size > 1024**2:
            raise ValueError("Saved program must be a regular file of at most 1 MiB")
        self.source = path.read_text(encoding="utf-8")
        if not self.source.strip():
            raise ValueError("Saved program must be nonempty")

    def solve(self, task, sandbox=None):
        return AgentResponse(answer=self.source, raw_output=self.source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--timeout-seconds", type=float, default=600)
    parser.add_argument(
        "--authority",
        choices=("search", "promotion", "final_held_out"),
        default="search",
    )
    args = parser.parse_args()
    run_id = args.run_id or f"evox-source-{uuid4().hex[:12]}"
    if not run_id or run_id in {".", ".."} or any(c in run_id for c in ("/", "\\")):
        raise ValueError("run-id must be a fresh single directory name")
    output = args.output.expanduser().resolve()
    if (output / run_id).exists() or (output / f"{run_id}.jsonl").exists():
        raise FileExistsError("Saved-program evaluation requires a fresh run-id")
    artifacts = ad.runner(
        run_id=run_id,
        output_dir=str(output),
        max_concurrent=1,
        num_samples=1,
        task_retries=0,
    ).compute(
        agent=ad.agent(
            "saved_python_program", version="artifact-v1", source=str(args.source)
        ),
        data=ad.dataset(
            "evox_native",
            catalog=str(args.catalog.expanduser().resolve()),
            task_id=args.task_id,
            authority=args.authority,
        ),
        scorer=ad.scorer.create(
            "evox_native",
            native={"python": args.python, "timeout_seconds": args.timeout_seconds},
        ),
    )
    records = artifacts.records()
    row = records[-1]
    print(
        json.dumps(
            {
                "result": str(artifacts.path),
                "task_id": row["task_id"],
                "score_status": row["score_status"],
                "score": row["score"],
                "correct": row["correct"],
                "metadata": row["score_metadata"],
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
