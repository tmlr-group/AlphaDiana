"""Canonical owners preserve real aliases, patch targets and trusted pickle globals."""

import importlib
import pickle
import subprocess
import sys

import pytest


OWNERS = {
    "alphadiana.harness.apollo": "alphadiana.integrations.apollo.adapter",
    "alphadiana.harness._internal.capture_records": "alphadiana.harness.capture.records",
    "alphadiana.harness._internal.capture_endpoint": "alphadiana.harness.capture.endpoint",
    "alphadiana.harness._internal.native_capture": "alphadiana.harness.capture.producer",
    "alphadiana.harness._internal.training_batches": "alphadiana.harness.capture.legacy_batches",
    "alphadiana.harness._internal.native_configuration": "alphadiana.harness._native.configuration",
    "alphadiana.harness._internal.native_invocation": "alphadiana.harness._native.invocation",
    "alphadiana.harness._internal.native_evidence": "alphadiana.harness._native.evidence",
    "alphadiana.harness._internal.native_process": "alphadiana.harness._native.process",
    "alphadiana.harness._internal.container_agent_runtime": "alphadiana.harness._native.container_runtime",
    "alphadiana.workflows.components": "alphadiana.workflows.setup.components",
    "alphadiana.workflows.observations": "alphadiana.measurement.observations",
}


@pytest.mark.parametrize("legacy,canonical", OWNERS.items())
def test_old_module_is_same_object_as_canonical_owner(legacy, canonical):
    assert importlib.import_module(legacy) is importlib.import_module(canonical)


def test_legacy_pickle_names_and_public_capture_are_unchanged():
    from alphadiana.harness.capture import TrainingCapture
    from alphadiana.harness.capture.records import PolicyIdentity
    from alphadiana.integrations.apollo import ApolloAgent
    from alphadiana.harness.apollo import ApolloAgent as LegacyApollo

    assert ApolloAgent is LegacyApollo
    assert ApolloAgent.__module__ == "alphadiana.harness.apollo"
    assert TrainingCapture.__module__ == "alphadiana.harness._internal.capture_records"
    value = PolicyIdentity("a" * 64, "b" * 64, "c" * 64)
    restored = pickle.loads(pickle.dumps(value))
    assert type(restored) is PolicyIdentity and restored == value


def test_registration_is_owned_below_workflow_composition(monkeypatch):
    from alphadiana.harness.registry import AgentRegistry, register_agent
    from alphadiana.workflows.setup import components
    from alphadiana.engine.components import AgentRegistry as LegacyRegistry

    assert AgentRegistry is components.AgentRegistry is LegacyRegistry
    marker = type("Subject", (), {})
    monkeypatch.setitem(AgentRegistry._registry, "layout-test", marker)
    assert components.AgentRegistry.get("layout-test") is marker
    assert register_agent.__globals__["AgentRegistry"] is AgentRegistry
    assert AgentRegistry.register.__code__.co_filename.endswith("harness/registry.py")


@pytest.mark.parametrize("legacy_first", [False, True])
def test_cold_optional_adapter_and_facade_imports(legacy_first):
    modules = ["alphadiana.harness.apollo", "alphadiana.integrations.apollo.adapter"]
    if not legacy_first:
        modules.reverse()
    code = f"""import importlib,sys
import alphadiana.integrations.apollo
assert 'alphaapollo' not in sys.modules
first=importlib.import_module({modules[0]!r})
second=importlib.import_module({modules[1]!r})
assert first is second
assert 'alphaapollo' not in sys.modules
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=20)
