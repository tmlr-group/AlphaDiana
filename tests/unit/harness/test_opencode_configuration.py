"""Public and runtime OpenCode preflight share strict, no-execution settings."""

import copy
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.harness.opencode import OPENCODE_CONFIG_API_VERSION, validate_config
from alphadiana.harness.opencode.agent import (
    OpenCodeAgent,
    _podman_launch_command,
    run_supports_directory,
)
from alphadiana.harness.opencode.container_runtime import (
    OpenCodeContainerRuntimeManager,
)
from alphadiana.harness.opencode.installation import OpenCodeInstallation


@pytest.mark.parametrize(
    "frontmatter",
    [
        "max_tokens: 1024",
        "options: {max_tokens: 1024}",
        "chat_template_kwargs: {enable_thinking: true}",
        "temperature: 0.8",
        "top_p: 0.1",
        "model: another/provider",
        "variant: high",
        "arbitrary_provider_parameter: true",
        "name: another-agent",
        "prompt: ignored-frontmatter-prompt",
    ],
)
@pytest.mark.parametrize("source", ["inline", "path"])
def test_agent_markdown_cannot_override_canonical_controls(
    tmp_path, frontmatter, source
):
    content = f"---\n{frontmatter}\n---\nReturn 23."
    if source == "inline":
        settings = {"agent_md_content": content}
        with pytest.raises(ValueError, match="frontmatter settings"):
            validate_config(settings)
    else:
        path = tmp_path / "agent.md"
        path.write_text(content)
        settings = {"agent_md_path": str(path)}
        validate_config(
            settings
        )  # Public pure preflight does not read deployment paths.
    with pytest.raises(ValueError, match="frontmatter settings"):
        OpenCodeAgent().setup(settings)


@pytest.mark.parametrize(
    "content",
    [
        "---\nsteps: 2",
        "---\n[invalid\n---",
        "---\n- steps\n---",
        "---\nsteps: true\n---",
        "---\nsteps: 0\n---",
        "---\nsteps: 1\nmaxSteps: 2\n---",
        "---\ndescription: 12\n---",
        "---\nhidden: string\n---",
        "---\ndisable: true\n---",
        "---\ndisable: 0\n---",
        "---\nmode: subagent\n---",
        "---\nmode: unknown\n---",
        "---\nmode: []\n---",
        "---\ncolor: '#abc'\n---",
        "---\ncolor: 23\n---",
        "---\ntools: {bash: allow}\n---",
        "---\ntools: {bash: false}\npermission: {bash: allow}\n---",
        "---\npermission: {bash: invalid}\n---",
        "---\npermission: {webfetch: {'*': deny}}\n---",
    ],
)
def test_agent_markdown_rejects_invalid_frontmatter(content):
    with pytest.raises(ValueError, match="OpenCode|not both"):
        validate_config({"agent_md_content": content})


@pytest.mark.parametrize("source", ["inline", "path"])
def test_invalid_selected_agent_fails_before_runtime(tmp_path, monkeypatch, source):
    def unexpected(*args, **kwargs):
        pytest.fail("invalid agent reached native execution")

    monkeypatch.setattr(subprocess, "Popen", unexpected)
    content = "---\nmode: subagent\n---\nA different candidate."
    settings = {"agent_md_content": content}
    if source == "path":
        path = tmp_path / "agent.md"
        path.write_text(content)
        settings = {"agent_md_path": str(path)}
    with pytest.raises(ValueError, match="selected agent mode"):
        OpenCodeAgent().setup(settings)


def test_valid_native_agent_metadata_and_scalar_permissions():
    validate_config(
        {
            "agent_md_content": """---
description: Bounded candidate
mode: all
hidden: false
disable: false
color: '#123abc'
permission: deny
steps: 1
---
Return the numeric result.
"""
        }
    )
    validate_config(
        {
            "agent_md_content": """---
steps: 18
permission:
  webfetch: deny
  websearch: deny
---
Use only the local task workspace.
"""
        }
    )


def test_fresh_session_can_be_ephemeral_and_version_prefix_is_normalized():
    validate_config({"fresh_session": True})
    validate_config({"seed": 0})
    with pytest.raises(ValueError, match="seed must be a non-negative integer"):
        validate_config({"seed": -1})
    assert OpenCodeInstallation._normalize_version("opencode v2.4.1\nextra") == "2.4.1"


def test_runner_budget_notice_fields_are_accepted():
    validate_config({"token_budget_notice": True, "context_window": 131072})
    with pytest.raises(ValueError, match="token_budget_notice must be a boolean"):
        validate_config({"token_budget_notice": 1})
    with pytest.raises(ValueError, match="context_window"):
        validate_config({"context_window": 0})


def test_opencode_2_4_1_does_not_emit_removed_directory_flag():
    assert run_supports_directory("1.3.2") is True
    assert run_supports_directory("2.4.0") is True
    assert run_supports_directory("2.4.1") is False


@pytest.mark.parametrize(
    "invalid,match",
    [
        ({"unknown_option": 1}, "Unsupported.*fields"),
        ({"image": "unused"}, "Unsupported.*fields"),
        ({"runtime": "process"}, "runtime must"),
        ({"runtime": "podman"}, "runtime must"),
        ({"controller_mode": "other"}, "controller_mode"),
        ({"temperature": float("nan")}, "temperature"),
        ({"temperature": -1}, "temperature"),
        ({"top_p": 1.1}, "top_p"),
        ({"top_k": 0}, "top_k"),
        ({"max_tool_calls": 0}, "max_tool_calls"),
        ({"max_tokens": True}, "max_tokens"),
        ({"max_tokens": 0}, "max_tokens"),
        ({"timeout": 0.5}, "timeout"),
        ({"timeout": None}, "timeout"),
        ({"enable_thinking": "false"}, "enable_thinking"),
        ({"streaming": "true"}, "streaming"),
        ({"streaming": False}, "always streams"),
        ({"variant": "low"}, "selectable variants"),
        ({"max_tokens": 30, "context_limit": 100, "output_limit": 20}, "max_tokens"),
        ({"tool_call": 0}, "tool_call"),
        ({"api_base": "file:///tmp/endpoint"}, "api_base"),
        ({"api_base": "${UNRESOLVED}"}, "api_base"),
        (
            {"runtime": "swebench_container", "logprob_proxy_host": "fixture"},
            "capture_logprobs",
        ),
        (
            {
                "runtime": "swebench_container",
                "capture_logprobs": True,
                "logprob_proxy_host": "first",
                "logprob_proxy_advertise_host": "second",
            },
            "not both",
        ),
        ({"model": "custom/a", "model_name": "b"}, "same provider model"),
        ({"model_name": "a", "api_model": "b"}, "same provider model"),
        ({"agent_md_path": "file.md", "agent_md_content": "override"}, "not both"),
        ({"agent": "../agent"}, "simple agent name"),
        ({"log_level": "TYPO"}, "log_level"),
        ({"controller_image": "ignored"}, "require.*controller"),
        ({"controller_mode": "docker", "opencode_bin": "ignored"}, "fixed.*image"),
        ({"skill_folder": "ignored"}, "require.*controller"),
        ({"permission": {"bash": "deny"}}, "swebench_container"),
        ({"runtime": "swebench_container", "persistent_memory": False}, "not consumed"),
        ({"runtime": "swebench_container", "controller_mode": "host"}, "not consumed"),
        ({"output_limit": 20}, "requires context_limit"),
        ({"context_limit": 100}, "including defaults"),
        ({"context_limit": 100, "output_limit": 100}, "output_limit"),
        ({"context_limit": 100, "output_limit": 20, "input_limit": 101}, "input_limit"),
        ({"output_budget": "unbounded"}, "output_budget"),
        (
            {
                "output_budget": "remaining_context",
                "context_limit": 64000,
                "max_tokens": 32000,
            },
            "fixed max_tokens",
        ),
        ({"output_budget": "remaining_context"}, "requires context_limit"),
        (
            {
                "output_budget": "remaining_context",
                "context_limit": 64000,
                "compaction_reserve_tokens": 64000,
            },
            "smaller than context_limit",
        ),
        ({"top_logprobs": 1}, "capture_logprobs"),
        ({"capture_logprobs": True, "top_logprobs": -1}, "top_logprobs"),
        ({"memory_freeze": True, "persistent_memory": True}, "requires a controller"),
        ({"compact_after_task": True, "persistent_memory": True}, "requires Docker"),
        ({"strict_memory": True}, "memory_enabled"),
        ({"memory_enabled": True}, "only controls.*strict_memory"),
        ({"memory_scope": "cross_sample"}, "persistent_memory"),
        ({"memory_scope": "unknown"}, "memory_scope"),
        (
            {"runtime": "swebench_container", "permission": {"bash": "yes"}},
            "permission actions",
        ),
        (
            {"runtime": "swebench_container", "input_limit": 20},
            "input_limit is not enforced",
        ),
    ],
)
def test_invalid_options_fail_before_setup_effects(monkeypatch, invalid, match):
    import alphadiana.harness.opencode.agent as module

    def unexpected(*args, **kwargs):
        pytest.fail("invalid configuration reached a runtime effect")

    monkeypatch.setattr(module, "PodmanCLI", unexpected)
    monkeypatch.setattr(module, "resolve_runtime_skill_folder", unexpected)
    monkeypatch.setattr(subprocess, "Popen", unexpected)
    with pytest.raises(ValueError, match=match):
        validate_config(invalid)
    with pytest.raises(ValueError, match=match):
        OpenCodeAgent().setup(invalid)
    errors = OpenCodeAgent.validate_experiment_config(
        SimpleNamespace(agent_config=invalid)
    )
    assert len(errors) == 1


def test_public_contract_is_no_execution_and_preserves_inputs(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("configuration validation launched work")

    monkeypatch.setattr(subprocess, "Popen", unexpected)
    config = {
        "model": "custom/organization/model",
        "model_name": "organization/model",
        "api_model": "organization/model",
        "api_base": "http://localhost:1234/v1",
        "controller_mode": "host",
        "opencode_bin": "/not-installed/opencode",
        "temperature": 0.2,
        "top_p": 0.9,
        "top_k": 20,
        "max_tokens": 64,
        "enable_thinking": False,
        "streaming": None,
        "context_limit": 4096,
        "output_limit": 128,
    }
    before = copy.deepcopy(config)
    validate_config(config)
    assert config == before
    assert OPENCODE_CONFIG_API_VERSION == 1


@pytest.mark.parametrize("request_cap", [None, 64])
def test_actual_cli_configuration_consumer_preserves_declared_controls(
    monkeypatch, request_cap
):
    from alphadiana.benchmarks.base import BenchmarkTask

    settings = {
        "controller_mode": "podman",
        "model": "custom/fixture",
        "api_base": "http://localhost:1234/v1",
        "api_key": "fixture",
        "temperature": 0.2,
        "top_p": 0.9,
        "top_k": 20,
        "max_tokens": request_cap,
        "enable_thinking": False,
        "streaming": True,
        "timeout": 15,
        "context_limit": 4096,
        "output_limit": 128,
        "tool_call": False,
        "agent": "helper",
        "agent_md_content": "Use bounded tools.",
        "system_prompt": "Only answer 42.",
    }
    validate_config(settings)
    agent = OpenCodeAgent()
    agent.setup(settings)
    observed = {}

    def execute(command, workdir, env):
        observed["config"] = json.loads(
            (Path(env["XDG_CONFIG_HOME"]) / "opencode/opencode.json").read_text()
        )
        observed["command"] = command
        observed["agent"] = (
            Path(env["XDG_CONFIG_HOME"]) / "opencode/agent/helper.md"
        ).read_text()
        return (
            json.dumps({"type": "text", "part": {"type": "text", "text": "42"}}),
            "",
            0,
        )

    monkeypatch.setattr(agent, "_run_in_podman", execute)
    try:
        assert agent.solve(BenchmarkTask("fixture", "question", "42")).answer == "42"
    finally:
        agent.teardown()
    provider = observed["config"]["provider"]["custom"]
    assert provider["npm"] == "@ai-sdk/openai-compatible"
    assert provider["options"] == {
        "baseURL": settings["api_base"],
        "apiKey": "fixture",
        "timeout": 15000,
    }
    assert provider["models"]["fixture"] == {
        "name": "fixture",
        "tool_call": False,
        "limit": {"context": 4096, "output": 128},
        "options": {
            "temperature": 0.2,
            "top_p": 0.9,
            "top_k": 20,
            **({"max_tokens": request_cap} if request_cap is not None else {}),
            "chat_template_kwargs": {"enable_thinking": False},
        },
    }
    assert observed["agent"] == settings["agent_md_content"]
    assert settings["system_prompt"] in observed["command"][-1]


def test_large_podman_prompt_is_file_backed(tmp_path):
    prompt = "complete public-best source\n" + "x" * 200_000
    launch = _podman_launch_command(
        ["/usr/local/bin/opencode", "run", "--format", "json", "--", prompt],
        str(tmp_path),
    )
    prompt_path = tmp_path / ".opencode-prompt.txt"
    assert prompt_path.read_text() == prompt
    assert len(launch) < 4_096
    assert prompt not in launch
    assert str(prompt_path) in launch
    assert " --file " in launch
    assert "Use the attached task specification." in launch


def test_direct_task_container_owner_rejects_ignored_options():
    with pytest.raises(ValueError, match="Unsupported.*fields"):
        OpenCodeContainerRuntimeManager({"logprob_capture": False})
    with pytest.raises(ValueError, match="not consumed"):
        OpenCodeContainerRuntimeManager({"agent_md_content": "ignored"})


def test_preparation_rejects_unknown_before_cache_or_runtime_effects(
    tmp_path, monkeypatch
):
    from alphadiana.harness.opencode.preparation import prepare_opencode

    def unexpected(*args, **kwargs):
        pytest.fail("invalid preparation reached a subprocess")

    monkeypatch.setattr(subprocess, "Popen", unexpected)
    cache = tmp_path / "not-created"
    with pytest.raises(ValueError, match="Unsupported.*fields"):
        prepare_opencode(
            {"opencode_version": "1.3.2", "ignored_typo": True}, cache_dir=cache
        )
    assert not cache.exists()
