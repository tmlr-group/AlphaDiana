"""CLI entry point for AlphaDiana."""

from __future__ import annotations

import json
import logging
import sys

import click

from alphadiana import command_api as provider

logger = logging.getLogger(__name__)

_ownership_failures = provider.ownership_failures
_warn_proxy = provider.warn_proxy


def _emit_warnings(warnings, *, err=False):
    if warnings:
        click.echo("Config validation warnings:", err=err)
        for warning in warnings:
            click.echo(f"  - {warning}", err=err)


def _preflight_terminal_bench2(config):
    count = provider.preflight_benchmark(config)
    if count is not None:
        click.echo(f"Terminal-Bench-2 tasks loaded: {count}")


def _run_event(stage, value):
    if stage == "validation":
        _emit_warnings(value.warnings, err=True)
    elif stage == "benchmark" and value is not None:
        click.echo(f"Terminal-Bench-2 tasks loaded: {value}")
    elif stage == "runtime" and value is not None:
        ports = value.ports
        click.echo(f"Pre-flight: checking ROCK services (admin={ports.admin_port}, proxy={ports.proxy_port}, redis={ports.redis_port})...")
        if not value.service_failures and not value.ownership_failures:
            click.echo("Pre-flight passed: admin ✓  proxy ✓  redis ✓")


def _show_runtime_failure(status):
    if status.service_failures:
        click.echo("Pre-flight FAILED — ROCK services not reachable:", err=True)
        for svc, err in status.service_failures.items():
            click.echo(f"  ✗ {svc}: {err}", err=True)
        click.echo("\nRun 'alphadiana env' to see full status and setup instructions.", err=True)
    else:
        click.echo("Pre-flight FAILED — configured ROCK ports belong to another checkout:", err=True)
        for svc, err in status.ownership_failures.items():
            click.echo(f"  ✗ {svc}: {err}", err=True)
        click.echo(
            "\nFix: regenerate isolated ports with "
            "'python scripts/setup/find_rock_ports.py --write-env scripts/.rock_ports.env' "
            "and restart ROCK services from this checkout.", err=True,
        )


@click.group()
def main():
    """AlphaDiana - Evaluation system for foundation models and agent systems."""
    pass


@main.command("compute")
@click.argument("config_yaml", type=click.Path(exists=True))
@click.option(
    "--override",
    "-o",
    multiple=True,
    help="Override config values, e.g. -o agent.config.temperature=0.5",
)
@click.option(
    "--redo-all",
    is_flag=True,
    default=False,
    help="Ignore checkpoint and redo all tasks.",
)
def run(config_yaml: str, override: tuple[str, ...], redo_all: bool):
    """Compute scored artifacts from a YAML configuration."""
    config = provider.load_config(config_yaml, overrides=override, redo_all=redo_all)
    try:
        summary = provider.run_experiment(config, observer=_run_event)
        click.echo(f"\nRun completed: {summary.run_id}")
        click.echo(f"  Accuracy:   {summary.accuracy:.4f}")
        click.echo(f"  Mean Score: {summary.mean_score:.4f}")
        pass_label = "Pass" if summary.samples_independent else "Sequential Any"
        avg_label = "Avg" if summary.samples_independent else "Sequential Mean"
        click.echo(f"  {pass_label}@{summary.num_samples}:    {summary.pass_at_k:.4f}")
        click.echo(f"  {avg_label}@{summary.num_samples}:     {summary.avg_at_k:.4f}")
        click.echo(f"  Tasks:      {summary.completed}/{summary.total_tasks} completed")
        for name, metric in sorted(summary.evaluation_metrics.items()):
            click.echo(
                f"  Metric {name}: mean={metric['mean']:.3f} "
                f"{metric['unit']} (n={metric['count']})"
            )
        if config.strict_report and summary.strict_report_failed:
            click.echo(
                "Strict report failed: " + ", ".join(summary.strict_report_issues),
                err=True,
            )
            sys.exit(1)
    except provider.ConfigValidationError as exc:
        click.echo("Config validation failed:", err=True)
        for error in exc.validation.errors:
            click.echo(f"  - {error}", err=True)
        sys.exit(1)
    except provider.BenchmarkPreflightError as exc:
        click.echo(f"Terminal-Bench-2 preflight failed: {exc}", err=True)
        sys.exit(1)
    except provider.RuntimePreflightError as exc:
        _show_runtime_failure(exc.status)
        sys.exit(1)
    except Exception as exc:
        logger.exception("Run failed")
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


# Keep existing scripts using "run" on the same execution path.
main.add_command(run, name="run")


@main.command()
@click.argument(
    "artifacts", nargs=-1, required=True,
    type=click.Path(exists=True, dir_okay=False),
)
@click.option(
    "--output-dir", type=click.Path(file_okay=False),
    help="Export tables and figures here; omit to print computed measurements as JSON.",
)
@click.option(
    "--formats", multiple=True, type=click.Choice(["pdf", "svg", "png"]),
    help="Export format; repeat to select several. Default: pdf, svg, png.",
)
@click.option("--judge", is_flag=True, help="Enable model-based action and failure annotations.")
@click.option("--model", help="Analysis model ID; defaults to ANALYSIS_MODEL.")
@click.option("--base-url", help="Analysis endpoint; defaults to ANALYSIS_BASE_URL.")
@click.option(
    "--api-key",
    help="Analysis API key; prefer the ANALYSIS_API_KEY environment variable.",
)
@click.option("--cache-dir", type=click.Path(file_okay=False), help="Judge annotation cache.")
def analyzer(
    artifacts: tuple[str, ...], output_dir: str | None, formats: tuple[str, ...],
    judge: bool, model: str | None, base_url: str | None, api_key: str | None,
    cache_dir: str | None,
):
    """Analyze saved artifacts with the same analyzer as the Python API."""
    import alphadiana as ad

    if formats and output_dir is None:
        raise click.UsageError("--formats requires --output-dir")
    try:
        analysis = ad.analyzer(
            artifacts, judge=judge, model=model, base_url=base_url,
            api_key=api_key, cache_dir=cache_dir,
        )
        result = (
            analysis.export(output_dir, formats=formats or ("pdf", "svg", "png"))
            if output_dir is not None else analysis.compute()
        )
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


@main.command()
@click.argument("config_yaml", type=click.Path(exists=True))
@click.option(
    "--override", "-o",
    multiple=True,
    help="Override config values, e.g. -o agent.config.temperature=0.5",
)
def validate(config_yaml: str, override: tuple[str, ...]):
    """Validate a YAML config file without running an experiment."""
    config = provider.load_config(config_yaml, overrides=override)
    validation = provider.validate_config(config)
    errors = validation.errors

    if errors:
        click.echo("Config validation failed:")
        for error in errors:
            click.echo(f"  - {error}")
        sys.exit(1)
    _emit_warnings(validation.warnings)
    try:
        _preflight_terminal_bench2(config)
    except Exception as exc:
        click.echo(f"Terminal-Bench-2 preflight failed: {exc}")
        sys.exit(1)
    click.echo("Config is valid.")


@main.command()
@click.argument("results_dir", type=click.Path(exists=True))
def report(results_dir: str):
    """Generate reports from existing result files in a directory."""
    reports = provider.saved_reports(results_dir)
    if not reports:
        click.echo("No .jsonl result files found in the directory.")
        return
    for report in reports:
        if report.summary is None:
            click.echo(f"Skipping {report.filename} (empty)")
            continue
        click.echo(report.markdown)
        if report.summary.strict_report_failed:
            click.echo("WARNING: " + ", ".join(report.summary.strict_report_issues))
        click.echo("")


@main.command()
@click.argument("config_yamls", nargs=-1, required=True, type=click.Path(exists=True))
@click.option("--parallel", is_flag=True, help="Run experiments in parallel.")
@click.option(
    "--override",
    "-o",
    multiple=True,
    help="Override config values applied to all configs.",
)
def batch(config_yamls: tuple[str, ...], parallel: bool, override: tuple[str, ...]):
    """Run multiple experiment configs sequentially or in parallel."""
    def show_validation(validation):
        if not validation.errors:
            _emit_warnings(validation.warnings)

    try:
        summaries = provider.run_batch(config_yamls, overrides=override,
            parallel=parallel, observer=show_validation)
    except provider.ConfigValidationError as exc:
        raise click.ClickException(
            "Config validation failed:\n" + "\n".join(f"  - {error}" for error in exc.validation.errors)
        ) from exc

    for summary in summaries:
        if summary is None:
            click.echo("  [FAILED]")
        else:
            click.echo(f"  {summary.run_id}: accuracy={summary.accuracy:.4f}")


@main.command()
def env():
    """Check ROCK environment status and service connectivity.

    Verifies that all required ROCK services (Redis, Ray, Admin, Proxy)
    are reachable. Run this before 'alphadiana run' with OpenClaw configs
    to catch connection issues early.

    If services are not running, prints the commands needed to start them.
    """
    environment = provider.environment_status()
    ports = environment.runtime.ports
    ports_file = environment.ports_file
    rock_root = environment.rock_root
    redis_container = environment.redis_container

    click.echo("ROCK Environment Status")
    click.echo("=" * 50)
    click.echo(f"  Ports file:  {ports_file or 'NOT FOUND'}")
    click.echo(f"  ROCK root:   {rock_root}")
    click.echo(f"  Admin:       {ports.base_url}")
    click.echo(f"  Proxy:       {ports.proxy_root_url}")
    click.echo(f"  Redis:       {LOCALHOST}:{ports.redis_port}")
    click.echo(f"  Ray:         {LOCALHOST}:{ports.ray_port}")
    click.echo()

    click.echo("Service Health Checks")
    click.echo("-" * 50)
    results = environment.runtime.services
    all_ok = True
    for service, status in results.items():
        if status is True:
            click.echo(f"  ✓ {service}")
        else:
            click.echo(f"  ✗ {service}: {status}")
            all_ok = False

    click.echo()
    click.echo("Ownership Checks")
    click.echo("-" * 50)
    ownership = environment.runtime.ownership
    ownership_failures = _ownership_failures(ownership)
    for service, status in ownership.items():
        if status is True:
            click.echo(f"  ✓ {service}")
        else:
            click.echo(f"  ✗ {service}: {status}")
            all_ok = False

    click.echo()
    if all_ok:
        click.echo("All services healthy. Ready for OpenClaw evaluation.")
    else:
        click.echo("Some services are unreachable.")
        click.echo()
        if ownership_failures:
            click.echo("Isolation fix:")
            click.echo("  python scripts/setup/find_rock_ports.py --write-env scripts/.rock_ports.env")
            click.echo("  source scripts/activate.sh")
            click.echo("  bash scripts/setup/start_openclaw.sh   # or bash scripts/setup/start_zeroclaw.sh")
            click.echo()
        click.echo("To start services, run:")
        click.echo("  bash scripts/setup/start_openclaw.sh   # or bash scripts/setup/start_zeroclaw.sh")
        click.echo("  # both paths run scripts/setup/security_guard.py --check first")
        click.echo()
        click.echo("Or start manually (remember to run scripts/setup/security_guard.py --check first):")
        click.echo("  # Redis")
        click.echo(
            f"  docker run -d --name {redis_container} -p 127.0.0.1:{ports.redis_port}:6379 "
            "redis/redis-stack-server:latest"
        )
        click.echo("  # Ray")
        click.echo(
            f"  cd {rock_root} && ray start --head --port={ports.ray_port} "
            f"--dashboard-port={ports.ray_dashboard_port} --disable-usage-stats"
        )
        click.echo("  # Admin")
        click.echo(
            f"  cd {rock_root} && python -m rock.admin.main --env local-proxy --role admin "
            f"--port {ports.admin_port} &"
        )
        click.echo("  # Proxy")
        click.echo(
            f"  cd {rock_root} && python -m rock.admin.main --env local-proxy --role proxy "
            f"--port {ports.proxy_port} &"
        )
        sys.exit(1)


LOCALHOST = "127.0.0.1"


@main.command("list-benchmarks")
def list_benchmarks():
    """List all registered benchmarks."""
    benchmarks = provider.registered_benchmarks()
    if benchmarks:
        click.echo("Registered benchmarks:")
        for name in benchmarks:
            click.echo(f"  - {name}")
    else:
        click.echo("No benchmarks registered.")
