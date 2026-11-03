from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from alphadiana.engine.campaign_api import (
    WAVE_ORDER as _WAVE_ORDER, RISK_ORDER as _RISK_ORDER,
    select_runs, materialize_runs, sort_runs as _sort_runs,
    DEFAULT_MANIFEST_PATH,
    collect_preflight_failures,
    expand_campaign,
    filter_runs,
    preflight_campaign,
    render_preflight_report,
    render_run_command,
    render_validate_command,
    summarize_runs,
)

def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "summary":
        return _cmd_summary(args)
    if args.command == "preflight":
        return _cmd_preflight(args)
    if args.command == "commands":
        return _cmd_commands(args)
    if args.command == "materialize":
        return _cmd_materialize(args)
    parser.error(f"unknown command: {args.command}")
    return 2


def _build_parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST_PATH),
        help="Campaign manifest path.",
    )
    shared.add_argument("--model", help="Filter by model id.")
    shared.add_argument("--benchmark", help="Filter by benchmark id.")
    shared.add_argument("--harness", help="Filter by harness id.")
    shared.add_argument("--wave", help="Filter by wave id.")
    shared.add_argument("--risk", help="Filter by risk id.")

    parser = argparse.ArgumentParser(
        description="Inspect and materialize the staged full-rollout campaign.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("summary", parents=[shared], help="Show the selected rollout matrix.")

    preflight_parser = subparsers.add_parser(
        "preflight",
        parents=[shared],
        help="Run rollout preflight checks.",
    )
    preflight_parser.add_argument("--probe-vllm", action="store_true", help="Probe /models on each vLLM endpoint.")
    preflight_parser.add_argument("--check-docker", action="store_true", help="Check Docker availability and required images.")
    preflight_parser.add_argument("--check-rock", action="store_true", help="Check ROCK admin/proxy/redis health.")
    preflight_parser.add_argument(
        "--skip-config-validation",
        action="store_true",
        help="Skip AlphaDiana config validation.",
    )

    commands_parser = subparsers.add_parser(
        "commands",
        parents=[shared],
        help="Print validate/run commands for the selected runs.",
    )
    commands_parser.add_argument(
        "--kind",
        choices=("validate", "run", "both"),
        default="both",
        help="Which command blocks to print.",
    )
    commands_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON instead of shell blocks.",
    )

    materialize_parser = subparsers.add_parser(
        "materialize",
        parents=[shared],
        help="Write runnable shell scripts for the selected runs.",
    )
    materialize_parser.add_argument(
        "--kind",
        choices=("validate", "run", "both"),
        default="run",
        help="Which command scripts to write.",
    )
    materialize_parser.add_argument(
        "--output-dir",
        type=Path,
        help="Output directory for generated scripts. Defaults under generated/rollout_campaigns/.",
    )

    return parser


def _selected_runs(args: argparse.Namespace):
    return select_runs(args.manifest, model=args.model, benchmark=args.benchmark,
        harness=args.harness, wave=args.wave, risk=args.risk)


def _cmd_summary(args: argparse.Namespace) -> int:
    runs = _selected_runs(args)
    summary = summarize_runs(runs)

    print(f"Manifest: {args.manifest}")
    print(f"Selected runs: {summary['total_runs']}")

    if not runs:
        return 1

    print("")
    print("By wave:")
    for wave, count in sorted(summary["waves"].items(), key=lambda item: (_WAVE_ORDER.get(item[0], 999), item[0])):
        print(f"  {wave}: {count}")

    print("")
    print("By risk:")
    for risk, count in sorted(summary["risks"].items(), key=lambda item: (_RISK_ORDER.get(item[0], 999), item[0])):
        print(f"  {risk}: {count}")

    print("")
    print("Runs:")
    for run in runs:
        print(
            "  "
            f"{run.run_id} | {run.path.benchmark} | {run.path.harness} | {run.model.id} | "
            f"{run.wave} | {run.risk} | {run.path.backend}"
        )
    return 0


def _cmd_preflight(args: argparse.Namespace) -> int:
    results = preflight_campaign(
        args.manifest,
        probe_vllm=args.probe_vllm,
        check_docker=args.check_docker,
        check_rock=args.check_rock,
        validate_configs=not args.skip_config_validation,
    )
    print(render_preflight_report(results))
    failures = collect_preflight_failures(results)
    return 1 if failures else 0


def _cmd_commands(args: argparse.Namespace) -> int:
    runs = _selected_runs(args)
    if not runs:
        print("No runs matched the requested filters.")
        return 1

    if args.json:
        payload = []
        for run in runs:
            item = {
                "run_id": run.run_id,
                "benchmark": run.path.benchmark,
                "harness": run.path.harness,
                "model": run.model.id,
                "wave": run.wave,
                "risk": run.risk,
                "backend": run.path.backend,
            }
            if args.kind in {"validate", "both"}:
                item["validate"] = render_validate_command(run)
            if args.kind in {"run", "both"}:
                item["run"] = render_run_command(run)
            payload.append(item)
        print(json.dumps(payload, indent=2))
        return 0

    for index, run in enumerate(runs):
        if index:
            print("")
        print(f"# {run.run_id}")
        print(f"# benchmark={run.path.benchmark} harness={run.path.harness} model={run.model.id}")
        print(f"# wave={run.wave} risk={run.risk} backend={run.path.backend}")
        if run.risk_notes:
            print(f"# notes={'; '.join(run.risk_notes)}")
        if args.kind in {"validate", "both"}:
            validate_command = render_validate_command(run)
            if validate_command:
                print("")
                print("# validate")
                print(validate_command)
        if args.kind in {"run", "both"}:
            print("")
            print("# run")
            print(render_run_command(run))
    return 0


def _cmd_materialize(args: argparse.Namespace) -> int:
    runs = _selected_runs(args)
    if not runs:
        print("No runs matched the requested filters.")
        return 1

    created_paths = materialize_runs(runs, output_dir=args.output_dir, kind=args.kind)

    for path in created_paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
