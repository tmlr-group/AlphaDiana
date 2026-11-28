"""Provider gates remain effective without the legacy command-line parser."""

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml
from click.testing import CliRunner

from alphadiana import command_api as api
from alphacore_cli.evaluation.commands import main
from alphadiana.workflows.runner import Runner
from alphadiana.harness.environments import rock_ports


def config_file(tmp_path, *, sandbox=""):
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({
        "run_id": "command-fixture", "output_dir": str(tmp_path / "results"),
        "agent": {"name": "direct_llm", "version": "v1",
            "config": {"api_base": "http://fixture", "model": "fixture"}},
        "benchmark": {"name": "custom"}, "scorer": {"name": "exact_match"},
        "sandbox": {"name": sandbox},
    }))
    return path


def test_command_import_does_not_load_presentation_or_start_workers(tmp_path):
    script = """
import sys
import alphadiana.command_api
import alphadiana.measurement.commands
from alphadiana.workflows.single_rollout import run_single
assert run_single.__module__ == 'alphadiana.workflows.single_rollout'
assert not any(name.startswith(('alphacore_cli.evaluation.commands', 'alphacore_cli', 'click', 'fastapi',
    'alphadiana.workflows.runner', 'alphadiana.measurement.runtime')) for name in sys.modules)
"""
    subprocess.run([sys.executable, "-c", script], check=True, cwd=tmp_path)


def test_invalid_config_fails_before_creating_runner_or_results(tmp_path, monkeypatch):
    path = tmp_path / "invalid.yaml"
    path.write_text("{}\n")
    setup = Mock()
    monkeypatch.setattr(Runner, "setup", setup)
    with pytest.raises(api.ConfigValidationError) as error:
        api.run_experiment(api.load_config(path))
    assert "agent_name is required" in error.value.validation.errors
    setup.assert_not_called()
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("phase", ["setup", "run"])
def test_run_failure_always_tears_down_owned_runner(tmp_path, monkeypatch, phase):
    setup, run, teardown = Mock(), Mock(), Mock()
    (setup if phase == "setup" else run).side_effect = RuntimeError("owned failure")
    monkeypatch.setattr(Runner, "setup", setup)
    monkeypatch.setattr(Runner, "run", run)
    monkeypatch.setattr(Runner, "teardown", teardown)
    with pytest.raises(RuntimeError, match="owned failure"):
        api.run_experiment(api.load_config(config_file(tmp_path)))
    teardown.assert_called_once()


@pytest.mark.parametrize("service_error,ownership_error,blocked", [
    ("docker", None, False), ("admin", None, True),
    (None, "proxy", True), (None, None, False),
])
def test_runtime_ownership_gate_and_docker_diagnostic_policy(
    tmp_path, monkeypatch, service_error, ownership_error, blocked,
):
    ports = SimpleNamespace(admin_port=1, proxy_port=2, redis_port=3)
    monkeypatch.setattr(rock_ports, "resolve_rock_ports_from_env", lambda: ports)
    services = {"admin": True, "docker": True}
    ownership = {"proxy": True}
    if service_error:
        services[service_error] = "unreachable"
    if ownership_error:
        ownership[ownership_error] = "another checkout"
    monkeypatch.setattr(rock_ports, "check_rock_services", lambda *a, **k: services)
    monkeypatch.setattr(rock_ports, "check_rock_service_ownership", lambda *a: ownership)
    setup, run, teardown = Mock(), Mock(return_value="summary"), Mock()
    monkeypatch.setattr(Runner, "setup", setup)
    monkeypatch.setattr(Runner, "run", run)
    monkeypatch.setattr(Runner, "teardown", teardown)
    config = api.load_config(config_file(tmp_path, sandbox="rock"))
    events = []
    if blocked:
        with pytest.raises(api.RuntimePreflightError):
            api.run_experiment(config, observer=lambda *event: events.append(event))
        setup.assert_not_called()
        teardown.assert_not_called()
    else:
        assert api.run_experiment(config, observer=lambda *event: events.append(event)) == "summary"
        teardown.assert_called_once()
    assert [event[0] for event in events] == ["validation", "benchmark", "runtime"]


def test_batch_validates_all_configs_before_any_execution(tmp_path, monkeypatch):
    from alphadiana.workflows.batch_runner import BatchRunner

    valid = config_file(tmp_path)
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text("run_id: invalid\n")
    run = Mock()
    monkeypatch.setattr(BatchRunner, "run", run)
    with pytest.raises(api.ConfigValidationError) as error:
        api.run_batch([valid, invalid])
    assert any(item.startswith("invalid: agent_name") for item in error.value.validation.errors)
    run.assert_not_called()


def test_environment_cli_retains_service_and_ownership_failures(monkeypatch):
    ports = SimpleNamespace(base_url="http://fixture", proxy_root_url="http://proxy",
        redis_port=3, ray_port=4, ray_dashboard_port=5, admin_port=1, proxy_port=2)
    monkeypatch.setattr(rock_ports, "resolve_rock_ports_from_env", lambda: ports)
    monkeypatch.setattr(rock_ports, "check_rock_services", lambda *a: {"docker": "unavailable"})
    monkeypatch.setattr(rock_ports, "check_rock_service_ownership", lambda *a: {"admin": "foreign"})
    status = api.environment_status()
    assert not status.healthy
    result = CliRunner().invoke(main, ["env"])
    assert result.exit_code == 1
    assert "docker: unavailable" in result.output
    assert "admin: foreign" in result.output
    assert "Isolation fix:" in result.output


def test_proxy_warning_never_logs_secret_value(monkeypatch, caplog):
    monkeypatch.setenv("HTTPS_PROXY", "http://private-user:private-password@example.invalid")
    assert api.warn_proxy()
    assert "HTTPS_PROXY" in caplog.text
    assert "private-password" not in caplog.text


def test_report_reads_each_result_file_by_its_exact_run_id(tmp_path):
    for run_id, correct in (("trial", True), ("trial.jsonl", False)):
        record = {
            "task_id": "one",
            "correct": correct,
            "score": float(correct),
            "score_status": "valid_scored",
        }
        (tmp_path / f"{run_id}.jsonl").write_text(json.dumps(record) + "\n")
    (tmp_path / "empty.jsonl").touch()
    (tmp_path / "folder.jsonl").mkdir()

    reports = api.saved_reports(tmp_path)
    assert [report.filename for report in reports] == [
        "empty.jsonl",
        "trial.jsonl",
        "trial.jsonl.jsonl",
    ]
    assert reports[0].summary is None
    assert reports[1].summary.run_id == "trial"
    assert reports[1].summary.accuracy == 1
    assert reports[2].summary.run_id == "trial.jsonl"
    assert reports[2].summary.accuracy == 0


def test_public_evox_checkout_helpers_preserve_identity():
    from alphadiana.benchmarks.skydiscover import problems as provider

    assert provider.source_tree_digest is provider._tree_digest
    assert provider.verify_source_checkout is provider._verify_checkout
