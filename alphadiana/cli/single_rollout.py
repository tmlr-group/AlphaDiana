"""Compatibility command for the public single-rollout provider."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from alphadiana.engine.single_rollout import (
    run_single, _SingleTaskBenchmark, _select_task, _record_payload,
)

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run one AlphaDiana task.")
    parser.add_argument("config_yaml", help="AlphaDiana experiment YAML config")
    parser.add_argument(
        "--task-id", help="Task ID when the config loads multiple tasks"
    )
    parser.add_argument(
        "--override",
        "-o",
        action="append",
        default=[],
        help="Config override such as agent.config.temperature=0.2",
    )
    parser.add_argument(
        "--import",
        dest="imports",
        action="append",
        default=[],
        metavar="MODULE",
        help="Plugin module to import before setup; may be repeated",
    )
    parser.add_argument(
        "--run-id", help="Fresh run ID; defaults to the config run_id plus a random suffix"
    )
    parser.add_argument("--output", help="Also write the JSON result to this file")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        payload = run_single(
            args.config_yaml,
            task_id=args.task_id,
            overrides=args.override,
            imports=args.imports,
            run_id=args.run_id,
        )
        code = 0
    except Exception as exc:
        payload = {
            "status": "error",
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
        code = 1
    text = json.dumps(payload, ensure_ascii=False)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
