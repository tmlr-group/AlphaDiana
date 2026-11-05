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
    from alphadiana.workflows.config import ConfigValidator as CanonicalValidator
    from alphadiana.workflows.config import ExperimentConfig as CanonicalConfig
    from alphadiana.workflows.config import experiment_config as old_config
    from alphadiana.workflows.config import experiment_config as new_config

    from alphadiana.workflows.runner import Runner
    assert workflows.Runner is Runner
    from alphadiana.workflows.task_dispatcher import TaskDispatcher
    assert workflows.TaskDispatcher is TaskDispatcher
    assert ConfigValidator is CanonicalValidator
    assert ExperimentConfig is CanonicalConfig
    value = ExperimentConfig("fixture", "", "fixture", "numeric", run_id="run")
    payload = pickle.dumps(value, protocol=0)
    old = payload.replace(b"alphadiana.workflows.config", b"alphadiana.engine.config")
    assert payload != old
    with pytest.raises(ModuleNotFoundError, match="alphadiana.engine"):
        pickle.loads(old)
    restored = pickle.loads(payload)
    assert type(restored) is CanonicalConfig and restored == value
    assert old_config is new_config
    assert old_config.REPO_ROOT == Path(new_config.__file__).resolve().parents[3]


def test_canonical_registry_registration_and_patch_reach_actual_workflow(monkeypatch):
    from alphadiana.workflows.setup.components import AgentRegistry as OldRegistry
    from alphadiana.workflows.setup.components import AgentRegistry
    import alphadiana.workflows.runner as old
    import alphadiana.workflows.runner as new

    marker = type("ExternalSubject", (), {})
    monkeypatch.setitem(OldRegistry._registry, "ownership_fixture", marker)
    assert AgentRegistry.get("ownership_fixture") is marker
    assert new.AgentRegistry is OldRegistry
    monkeypatch.setattr(old, "AgentRegistry", marker)
    assert new.Runner.setup.__globals__["AgentRegistry"] is marker


def test_versioned_campaign_and_single_rollout_entry_points_are_unchanged():
    from alphadiana.workflows import campaign_api as old_campaign
    from alphadiana.workflows import campaign_api
    from alphadiana.workflows import single_rollout as old_rollout
    from alphadiana.workflows import single_rollout

    assert campaign_api.CAMPAIGN_API_VERSION == 1
    assert old_campaign.select_runs is campaign_api.select_runs
    assert old_campaign.materialize_runs is campaign_api.materialize_runs
    assert old_rollout.run_single is single_rollout.run_single


@pytest.mark.parametrize("old_first", [False, True])
def test_workflow_import_is_cold_and_alias_order_does_not_duplicate_registries(
    old_first,
):
    code = f"""
import importlib,sys
import alphadiana.workflows
assert 'alphadiana.workflows.runner' not in sys.modules
assert 'alphadiana.analysis.export' not in sys.modules
assert 'alphaapollo' not in sys.modules and 'alphahebe' not in sys.modules
names=['alphadiana.workflows.setup.components','alphadiana.workflows.setup.components']
if not {old_first!r}: names.reverse()
a,b=(importlib.import_module(name) for name in names)
assert a is b and a.AgentRegistry is b.AgentRegistry
assert 'alphadiana.workflows.runner' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
