"""Immutable deny-all configuration rejects extension escape routes preflight."""

import importlib.util
from pathlib import Path

import pytest

from alphadiana.harness._native import configuration

BASE = {
    "image": "sha256:" + "a" * 64,
    "model": "fixture",
    "api_base": "http://fixture.invalid/v1",
}


@pytest.mark.parametrize("harness", ["pi", "deepseek_harness"])
@pytest.mark.parametrize("value", [True, False])
def test_disable_tools_is_an_explicit_boolean(harness, value):
    configuration.validate_config({**BASE, "disable_tools": value}, harness=harness)


@pytest.mark.parametrize("value", [0, 1, "true", None, []])
def test_disable_tools_rejects_non_boolean_before_effects(value):
    with pytest.raises(ValueError, match="must be a boolean"):
        configuration.validate_config({**BASE, "disable_tools": value})


@pytest.mark.parametrize(
    "field", ["candidate_root", "candidate_entry", "candidate_digest", "tool_session"]
)
def test_disabled_tools_rejects_candidate_startup_and_mcp_extensions(field):
    with pytest.raises(ValueError, match="cannot be combined"):
        configuration.validate_config(
            {**BASE, "disable_tools": True, field: "untrusted"}
        )


def test_deepseek_disables_native_tools_and_requires_monotonic_guard():
    path = Path(configuration.__file__).parent / "deploy/bridge.py"
    spec = importlib.util.spec_from_file_location("disabled_tools_bridge", path)
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    with pytest.raises(ValueError, match="trusted registry guard"):
        bridge.deepseek_patches({"disable_tools": True})
    patches = bridge.deepseek_patches(
        {"disable_tools": True, "shell_mode": "subprocess"},
        tools_guard_path="/owned/guard.mjs",
    )
    assert {row["id"] for row in patches if row.get("disabled")} == {
        "persistent-bash",
        "terminal-bash",
        "persistent-pwsh",
        "terminal-pwsh",
        "str-replace-editor",
    }
    assert patches[-1] == {
        "insert": [{"id": "diana-disabled-tools", "name": "/owned/guard.mjs"}]
    }
    assert "dsh-tool-bash" not in str(patches)
