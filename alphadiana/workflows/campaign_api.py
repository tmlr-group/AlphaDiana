"""Public campaign selection and script materialization operations."""
from __future__ import annotations

from pathlib import Path
from collections.abc import Sequence

from .rollout_campaign import (
    DEFAULT_MANIFEST_PATH, ConcreteRun,
    collect_preflight_failures as collect_preflight_failures,
    expand_campaign, filter_runs,
    preflight_campaign as preflight_campaign,
    render_preflight_report as render_preflight_report,
    render_run_command, render_validate_command,
    summarize_runs as summarize_runs,
)

from .campaign import CampaignPlan as CampaignPlan, plan_campaign as plan_campaign

CAMPAIGN_API_VERSION = 1

WAVE_ORDER = {
    "wave_a_mainline": 0,
    "wave_b_official": 1,
    "wave_c_high_risk": 2,
    "wave_d_blocked": 3,
}
RISK_ORDER = {
    "mainline": 0,
    "official_checkout": 1,
    "high_risk": 2,
    "blocked_but_requested": 3,
}


def sort_runs(runs):
    return sorted(
        runs,
        key=lambda run: (
            WAVE_ORDER.get(run.wave, 999),
            RISK_ORDER.get(run.risk, 999),
            run.path.benchmark,
            run.path.harness,
            run.model.id,
        ),
    )



def select_runs(
    manifest: str | Path = DEFAULT_MANIFEST_PATH, *, model: str | None = None,
    benchmark: str | None = None, harness: str | None = None,
    wave: str | None = None, risk: str | None = None,
) -> list[ConcreteRun]:
    """Expand, filter, and order runs by the historical wave/risk priority."""
    return sort_runs(filter_runs(expand_campaign(manifest), model=model,
        benchmark=benchmark, harness=harness, wave=wave, risk=risk))


def materialize_runs(
    runs: Sequence[ConcreteRun], *, output_dir: Path | None = None,
    kind: str = "run",
) -> list[Path]:
    """Write executable scripts; preserve existing overwrite and path defaults."""
    if kind not in {"validate", "run", "both"}:
        raise ValueError("kind must be validate, run, or both")
    if not runs:
        return []
    from alphadiana.results.paths import relative_result_path

    ids = [run.run_id for run in runs]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate campaign script destinations")
    for run_id in ids:
        relative_result_path(run_id, label="Campaign run ID")
    output_dir = output_dir or Path("generated") / "rollout_campaigns" / runs[0].campaign_id
    output_dir.mkdir(parents=True, exist_ok=True)
    created = []
    for run in runs:
        created.extend(_write_scripts_for_run(output_dir, run, kind=kind))
    return created


def _write_scripts_for_run(output_dir: Path, run, *, kind: str) -> list[Path]:
    created: list[Path] = []

    if kind in {"validate", "both"}:
        validate_command = render_validate_command(run)
        if validate_command:
            validate_path = output_dir / f"validate__{run.run_id}.sh"
            validate_path.write_text(_script_body(run, validate_command, label="validate"), encoding="utf-8")
            validate_path.chmod(0o755)
            created.append(validate_path)

    if kind in {"run", "both"}:
        run_path = output_dir / f"run__{run.run_id}.sh"
        run_path.write_text(_script_body(run, render_run_command(run), label="run"), encoding="utf-8")
        run_path.chmod(0o755)
        created.append(run_path)

    return created


def _script_body(run, command: str, *, label: str) -> str:
    metadata = {
        "run_id": run.run_id,
        "label": label,
        "benchmark": run.path.benchmark,
        "harness": run.path.harness,
        "model": run.model.id,
        "wave": run.wave,
        "risk": run.risk,
    }
    comments = []
    for key, value in metadata.items():
        escaped = value.replace("\r", "\\r").replace("\n", "\\n")
        comments.append(f"# {key}: {escaped}\n")
    return "#!/usr/bin/env bash\nset -euo pipefail\n\n" + "".join(comments) + f"\n{command}\n"

