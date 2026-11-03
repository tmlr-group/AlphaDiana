"""Run both frozen judge arms on an evaluator-owned calibration manifest."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .batch import run_calibration
from .calibration import CalibrationManifest
from .contracts import JudgmentRequest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--requests", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    from .runtime import MeasurementConfig, MeasurementJudge

    manifest = CalibrationManifest.read(args.manifest)
    requests = tuple(
        JudgmentRequest.from_dict(json.loads(line))
        for line in args.requests.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    manifest.validate_requests(requests)
    config = MeasurementConfig(**json.loads(args.config.read_text(encoding="utf-8")))
    credential = os.environ.get(args.api_key_env, "")
    callbacks = {}
    for arm in ("pi", "direct"):
        judge = MeasurementJudge(config, arm=arm, api_key=credential)

        def measure(request, execution_id, output, judge=judge):
            return judge.judge(request, execution_id=execution_id, output_dir=output)

        callbacks[arm] = measure
    summary = run_calibration(
        manifest, requests, callbacks, output=args.output, repeats=args.repeats
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if all(arm["valid"] for arm in summary["arms"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
