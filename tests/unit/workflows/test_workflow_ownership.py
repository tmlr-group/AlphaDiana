"""Canonical evaluation workflows preserve their supported engine contracts."""

import importlib
import pickle
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("name", ["runner", "batch_runner", "task_dispatcher", "rollout_campaign", "campaign_api", "single_rollout", "setup.components", "config.experiment_config", "config.validator"])
def test_workflow_module_has_one_canonical_owner(name):
    module = importlib.import_module(f"alphadiana.workflows.{name}")
    assert module.__name__ == f"alphadiana.workflows.{name}"
    assert "/workflows/" in module.__file__


def test_public_workflows_roundtrip_and_historical_pickle_boundary():
    import alphadiana.workflows as workflows
    from alphadiana.workflows.config import ConfigValidator, ExperimentConfig
    from alphadiana.workflows.config import experiment_config, validator

    from alphadiana.workflows.runner import Runner
    assert workflows.Runner is Runner
    from alphadiana.workflows.task_dispatcher import TaskDispatcher
    assert workflows.TaskDispatcher is TaskDispatcher
    assert ConfigValidator is validator.ConfigValidator
    assert ExperimentConfig is experiment_config.ExperimentConfig
    value = ExperimentConfig("fixture", "", "fixture", "numeric", run_id="run")
    payload = pickle.dumps(value, protocol=0)
    old = payload.replace(b"alphadiana.workflows.config", b"alphadiana.engine.config")
    assert payload != old
    with pytest.raises(ModuleNotFoundError, match="alphadiana.engine"):
        pickle.loads(old)
    restored = pickle.loads(payload)
    assert type(restored) is ExperimentConfig and restored == value
    assert experiment_config.REPO_ROOT == Path(experiment_config.__file__).resolve().parents[3]


def test_canonical_registry_registration_and_patch_reach_actual_workflow(monkeypatch):
    from alphadiana.workflows.setup.components import AgentRegistry
    from alphadiana.workflows import runner

    marker = type("ExternalSubject", (), {})
    monkeypatch.setitem(AgentRegistry._registry, "ownership_fixture", marker)
    assert AgentRegistry.get("ownership_fixture") is marker
    assert runner.AgentRegistry is AgentRegistry
    monkeypatch.setattr(runner, "AgentRegistry", marker)
    assert runner.Runner.setup.__globals__["AgentRegistry"] is marker


def test_source_config_keeps_relative_output_anchored_to_source(tmp_path, monkeypatch):
    from alphadiana.workflows.config import experiment_config

    monkeypatch.chdir(tmp_path)
    config = experiment_config.ExperimentConfig.from_mapping({"output_dir": "custom-results"})
    assert Path(config.output_dir) == experiment_config.REPO_ROOT / "custom-results"


def test_installed_config_uses_working_directory_for_relative_output(tmp_path, monkeypatch):
    from alphadiana.workflows.config import experiment_config

    installed = tmp_path / "site-packages"
    workspace = tmp_path / "workspace"
    installed.mkdir()
    workspace.mkdir()
    monkeypatch.setattr(experiment_config, "REPO_ROOT", installed)
    monkeypatch.chdir(workspace)
    build = experiment_config.ExperimentConfig.from_mapping

    assert Path(build({}).output_dir) == workspace / "results"
    assert Path(build({"output_dir": "custom-results"}).output_dir) == workspace / "custom-results"
    assert Path(build({"output_dir": str(tmp_path / "elsewhere")}).output_dir) == tmp_path / "elsewhere"


def test_versioned_campaign_and_single_rollout_entry_points_have_one_owner():
    from alphadiana.workflows import campaign_api, single_rollout

    assert campaign_api.CAMPAIGN_API_VERSION == 1
    assert campaign_api.select_runs.__module__ == campaign_api.__name__
    assert campaign_api.materialize_runs.__module__ == campaign_api.__name__
    assert single_rollout.run_single.__module__ == single_rollout.__name__


def test_workflow_import_is_cold_before_explicit_component_registration():
    code = """
import sys
import alphadiana.workflows
assert 'alphadiana.workflows.runner' not in sys.modules
assert 'alphadiana.analysis.export' not in sys.modules
assert 'alphaapollo' not in sys.modules and 'alphahebe' not in sys.modules
from alphadiana.workflows.setup.components import AgentRegistry
assert AgentRegistry.__module__ == 'alphadiana.harness.registry'
assert 'alphadiana.workflows.runner' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
