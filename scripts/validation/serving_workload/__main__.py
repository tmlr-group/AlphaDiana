"""Freeze then execute an explicitly bounded native Mac serving protocol."""

import argparse
import asyncio
import json
import time
from pathlib import Path

from .protocol import freeze, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["freeze", "run"])
    parser.add_argument("--protocol", type=Path)
    parser.add_argument("--deployment", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "freeze":
        if not args.protocol or not args.deployment:
            parser.error("freeze requires --protocol and --deployment")
        freeze(args.protocol, args.deployment, args.output)
        return
    manifest = verify(args.output)
    from .runner import Experiment

    with (args.output / "run-start.json").open("x") as stream:
        json.dump({"started_unix": time.time()}, stream)
    experiment = Experiment(manifest, args.output)
    result = {"outcome": "failed", "phases": experiment.phases}
    started = time.monotonic()
    try:
        asyncio.run(
            asyncio.wait_for(
                experiment.run(), manifest["protocol"]["limits"]["wall_seconds"]
            )
        )
        result["outcome"] = "completed"
    except BaseException as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        result["wall_seconds"] = time.monotonic() - started
        result["dispatch_count"] = len(experiment.budget.events)
        result["requested_output_tokens"] = experiment.budget.tokens
        (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        (args.output / "dispatches.json").write_text(
            json.dumps(experiment.budget.events, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
