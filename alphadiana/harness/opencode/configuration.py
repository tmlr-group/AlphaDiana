"""Pure configuration contract for the registered OpenCode harness.

The selected runtime owns applicability. Validation inspects no deployment paths, environment, processes, images or
models; setup and experiment preflight share this contract.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from urllib.parse import urlsplit

import yaml

_BOOLEAN = {
    "token_budget_notice",
    "tool_call",
    "print_logs",
    "capture_logprobs",
    "persistent_memory",
    "memory_enabled",
    "strict_memory",
    "compact_after_task",
    "fresh_session",
    "memory_freeze",
    "oracle_feedback",
}
_OPTIONAL_BOOLEAN = {"enable_thinking", "streaming"}
_TEXT = {
    "runtime",
    "controller_mode",
    "controller_image",
    "controller_network",
    "model",
    "model_name",
    "api_model",
    "api_base",
    "api_key",
    "variant",
    "agent",
    "agent_md_path",
    "agent_md_content",
    "log_level",
    "system_prompt",
    "skill_folder",
    "opencode_bin",
    "opencode_version",
    "podman_host_ip",
    "memory_scope",
    "output_budget",
    "logprob_proxy_bind_host",
    "logprob_proxy_advertise_host",
    "logprob_proxy_host",
}
_POSITIVE_INTEGER = {
    "timeout",
    "max_tokens",
    "context_window",
    "context_limit",
    "output_limit",
    "input_limit",
    "top_k",
    "max_tool_calls",
    "compaction_reserve_tokens",
}
_NONNEGATIVE_INTEGER = {"seed"}
_FIELDS = (
    _BOOLEAN
    | _OPTIONAL_BOOLEAN
    | _TEXT
    | _POSITIVE_INTEGER
    | _NONNEGATIVE_INTEGER
    | {
        "temperature",
        "top_p",
        "top_logprobs",
        "install_opencode_command",
        "prepared_runtime",
        "permission",
        "_podman_runtime",
    }
)
_CONTROLLER = {"controller_image", "controller_network", "skill_folder"}
_SWE_ONLY = {
    "permission",
    "logprob_proxy_bind_host",
    "logprob_proxy_advertise_host",
    "logprob_proxy_host",
}
_CLI_ONLY = {
    "controller_mode",
    "controller_image",
    "controller_network",
    "prepared_runtime",
    "podman_host_ip",
    "_podman_runtime",
    "opencode_bin",
    "skill_folder",
    "agent_md_path",
    "agent_md_content",
    "persistent_memory",
    "memory_enabled",
    "strict_memory",
    "compact_after_task",
    "fresh_session",
    "memory_freeze",
    "oracle_feedback",
}


def validate_software_config(config: Mapping) -> None:
    """Validate version and prepared-image identity without inspecting an image."""
    from alphadiana.harness.opencode.installation import OpenCodeInstallation
    from alphadiana.harness.opencode.preparation import validate_prepared_runtime

    installation = OpenCodeInstallation.from_config(config)
    runtime = config.get("runtime") or ""
    mode = config.get("controller_mode") or "host"
    if installation.version:
        installation.require_pin()
        if runtime not in {"", "swebench_container"}:
            raise ValueError(
                "Pinned OpenCode runtime must be empty or swebench_container"
            )
        if runtime != "swebench_container" and mode != "podman":
            raise ValueError(
                "opencode_version requires Podman or swebench_container execution"
            )
    if "prepared_runtime" in config:
        if "controller_image" in config:
            raise ValueError("Use prepared_runtime or controller_image, not both")
        if runtime or mode != "podman":
            raise ValueError("prepared_runtime requires the Podman controller")
        installation.require_pin()
        validate_prepared_runtime(
            config["prepared_runtime"], version=installation.version
        )


def _unsupported(config, fields, reason):
    present = fields.intersection(config)
    if present:
        raise ValueError(f"OpenCode settings {sorted(present)} {reason}")


def validate_config(config: Mapping) -> None:
    """Reject unknown, malformed, conflicting and unconsumed OpenCode settings."""
    if not isinstance(config, Mapping) or any(
        not isinstance(key, str) for key in config
    ):
        raise ValueError("OpenCode configuration must be a mapping with string keys")
    unknown = set(config) - _FIELDS
    if unknown:
        raise ValueError(
            f"Unsupported OpenCode configuration fields: {sorted(unknown)}"
        )
    for key in _TEXT.intersection(config):
        value = config[key]
        if value is None and key in {"runtime", "controller_mode"}:
            continue
        if not isinstance(value, str) or "\0" in value:
            raise ValueError(f"OpenCode {key} must be text without NUL characters")
        if (
            key not in {"system_prompt", "agent_md_content", "api_key"}
            and value != value.strip()
        ):
            raise ValueError(f"OpenCode {key} must not contain surrounding whitespace")
    for key in _BOOLEAN.intersection(config):
        if type(config[key]) is not bool:
            raise ValueError(f"OpenCode {key} must be a boolean")
    for key in _OPTIONAL_BOOLEAN.intersection(config):
        if config[key] is not None and type(config[key]) is not bool:
            raise ValueError(f"OpenCode {key} must be a boolean or null")
    for key in _POSITIVE_INTEGER.intersection(config):
        value = config[key]
        if value is None and key in {
            "max_tokens",
            "context_limit",
            "output_limit",
            "input_limit",
        }:
            continue
        if type(value) is not int or value <= 0:
            raise ValueError(f"OpenCode {key} must be a positive integer")
    for key in _NONNEGATIVE_INTEGER.intersection(config):
        if type(config[key]) is not int or config[key] < 0:
            raise ValueError(f"OpenCode {key} must be a non-negative integer")
    for key in {"temperature", "top_p"}.intersection(config):
        value = config[key]
        if value is not None and (
            type(value) not in {int, float}
            or not math.isfinite(value)
            or (value < 0 if key == "temperature" else not 0 < value <= 1)
        ):
            raise ValueError(f"OpenCode {key} must be finite and in its sampling range")
    if "top_logprobs" in config:
        if type(config["top_logprobs"]) is not int or config["top_logprobs"] < 0:
            raise ValueError("OpenCode top_logprobs must be a nonnegative integer")
        if not config.get("capture_logprobs", False):
            raise ValueError("OpenCode top_logprobs requires capture_logprobs=true")
    if (
        "install_opencode_command" in config
        and config["install_opencode_command"] is not None
    ):
        value = config["install_opencode_command"]
        if not isinstance(value, str) or "\0" in value:
            raise ValueError("install_opencode_command must be text or null")
    runtime = config.get("runtime") or ""
    mode = config.get("controller_mode") or "host"
    if runtime not in {"", "swebench_container"}:
        raise ValueError(
            "OpenCode runtime must be empty or swebench_container; use controller_mode for CLI execution"
        )
    if mode not in {"host", "docker", "podman"}:
        raise ValueError("OpenCode controller_mode must be host, docker or podman")
    if runtime == "swebench_container":
        _unsupported(config, _CLI_ONLY, "are not consumed by swebench_container")
    else:
        _unsupported(config, _SWE_ONLY, "require runtime=swebench_container")
        if mode == "host":
            _unsupported(config, _CONTROLLER, "require a Docker or Podman controller")
        else:
            _unsupported(config, {"opencode_bin"}, "are fixed by the controller image")
        if mode != "podman":
            _unsupported(
                config,
                {"podman_host_ip", "_podman_runtime"},
                "require controller_mode=podman",
            )
        if "install_opencode_command" in config and mode != "podman":
            raise ValueError(
                "install_opencode_command requires Podman preparation or swebench_container"
            )
    if (
        "install_opencode_command" in config
        and not runtime
        and not config.get("opencode_version")
    ):
        raise ValueError(
            "Podman installer recipe requires an explicit opencode_version"
        )
    if "_podman_runtime" in config and not all(
        callable(getattr(config["_podman_runtime"], key, None))
        for key in ("run", "exec", "inspect")
    ):
        raise ValueError(
            "_podman_runtime must provide the programmatic Podman transport"
        )
    if "logprob_proxy_host" in config and "logprob_proxy_advertise_host" in config:
        raise ValueError(
            "Use logprob_proxy_host or logprob_proxy_advertise_host, not both"
        )
    if config.get("agent_md_path") and config.get("agent_md_content"):
        raise ValueError("Use agent_md_path or agent_md_content, not both")
    if config.get("agent_md_content"):
        validate_agent_markdown(config["agent_md_content"])
    if config.get("log_level", "") not in {"", "DEBUG", "INFO", "WARN", "ERROR"}:
        raise ValueError("OpenCode log_level must be DEBUG, INFO, WARN or ERROR")
    if config.get("agent") and not re.fullmatch(r"[A-Za-z0-9_.-]+", config["agent"]):
        raise ValueError("OpenCode agent must be a simple agent name")
    for key in ("controller_image", "controller_network", "opencode_bin"):
        if key in config and not config[key]:
            raise ValueError(f"OpenCode {key} must not be empty")
    explicit_models = []
    if config.get("model"):
        model = config["model"]
        explicit_models.append(model.split("/", 1)[1] if "/" in model else model)
    explicit_models.extend(
        config[key] for key in ("model_name", "api_model") if config.get(key)
    )
    if len(set(explicit_models)) > 1:
        raise ValueError(
            "OpenCode model, model_name and api_model must identify the same provider model"
        )
    if config.get("api_base"):
        try:
            url = urlsplit(config["api_base"])
            valid = url.scheme in {"http", "https"} and url.hostname and url.port != 0
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("OpenCode api_base must be an absolute HTTP(S) endpoint")
    if _SWE_ONLY.intersection(config) - {"permission"} and not config.get(
        "capture_logprobs", False
    ):
        raise ValueError(
            "OpenCode logprob proxy settings require capture_logprobs=true"
        )
    _validate_limits(config, runtime)
    _validate_memory(config, mode)
    _validate_permission(config)
    validate_software_config(config)


def validate_agent_markdown(content: str) -> None:
    """Keep inference settings in their canonical owner, outside native agent options.

    OpenCode promotes unknown frontmatter keys into agent.options, which override
    model.options. Even a max_tokens key would otherwise bypass the declared cap.
    Path-backed content is read and frozen by setup, not by pure config validation.
    """
    content = content.strip()
    if not content.startswith("---"):
        return
    frontmatter = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n---(?:\s|$)", content, re.S)
    if frontmatter is None:
        raise ValueError("OpenCode agent markdown requires closed YAML frontmatter")
    try:
        metadata = yaml.safe_load(frontmatter.group(1))
    except yaml.YAMLError as exc:
        raise ValueError(
            "OpenCode agent markdown has invalid YAML frontmatter"
        ) from exc
    if metadata is None:
        return
    if not isinstance(metadata, dict) or any(not isinstance(k, str) for k in metadata):
        raise ValueError("OpenCode agent frontmatter must be a string-keyed mapping")
    allowed = {
        "description",
        "mode",
        "hidden",
        "color",
        "steps",
        "maxSteps",
        "permission",
        "disable",
        "tools",
    }
    unsupported = set(metadata) - allowed
    if unsupported:
        raise ValueError(
            f"OpenCode agent frontmatter settings {sorted(unsupported)} are unsupported; "
            "declare model and inference controls in the top-level configuration"
        )
    for key in ("steps", "maxSteps"):
        if key in metadata and (type(metadata[key]) is not int or metadata[key] <= 0):
            raise ValueError(f"OpenCode agent {key} must be a positive integer")
    if "steps" in metadata and "maxSteps" in metadata:
        raise ValueError("Use agent steps or maxSteps, not both")
    if "description" in metadata and not isinstance(metadata["description"], str):
        raise ValueError("OpenCode agent description must be text")
    for key in ("hidden", "disable"):
        if key in metadata and type(metadata[key]) is not bool:
            raise ValueError(f"OpenCode agent {key} must be a boolean")
    if metadata.get("disable"):
        raise ValueError("OpenCode selected agent cannot be disabled")
    if "mode" in metadata and (
        not isinstance(metadata["mode"], str)
        or metadata["mode"] not in {"primary", "all"}
    ):
        raise ValueError("OpenCode selected agent mode must be primary or all")
    if "color" in metadata:
        color = metadata["color"]
        if not isinstance(color, str) or (
            not re.fullmatch(r"#[0-9a-fA-F]{6}", color)
            and color
            not in {
                "primary",
                "secondary",
                "accent",
                "success",
                "warning",
                "error",
                "info",
            }
        ):
            raise ValueError("OpenCode agent color must be a native hex or theme color")
    if "tools" in metadata:
        tools = metadata["tools"]
        if not isinstance(tools, dict) or any(
            not isinstance(key, str) or type(value) is not bool
            for key, value in tools.items()
        ):
            raise ValueError("OpenCode agent tools must map tool names to booleans")
        if "permission" in metadata:
            raise ValueError("Use agent tools or permission, not both")
    if "permission" in metadata:
        permissions = metadata["permission"]
        if isinstance(permissions, str):
            permissions = {"*": permissions}
        _validate_permission({"permission": permissions})
        for key in {
            "todowrite",
            "todoread",
            "question",
            "webfetch",
            "websearch",
            "codesearch",
            "doom_loop",
        }:
            if isinstance(permissions.get(key), dict):
                raise ValueError(
                    f"OpenCode agent permission {key} requires a scalar action"
                )


def _validate_limits(config, runtime):
    context, output, incoming = (
        config.get(key) for key in ("context_limit", "output_limit", "input_limit")
    )
    if output is not None and context is None:
        raise ValueError("OpenCode output_limit requires context_limit")
    if incoming is not None:
        raise ValueError(
            "OpenCode input_limit is not enforced by the native runtime; use context_limit"
        )
    if config.get("streaming") is False:
        raise ValueError("OpenCode always streams; streaming=false is not supported")
    if config.get("variant"):
        raise ValueError("OpenCode custom models do not define selectable variants")
    output_budget = config.get("output_budget", "fixed")
    if output_budget not in {"fixed", "remaining_context"}:
        raise ValueError("OpenCode output_budget must be fixed or remaining_context")
    if output_budget == "remaining_context":
        if context is None:
            raise ValueError("remaining_context requires context_limit")
        if config.get("max_tokens") is not None:
            raise ValueError("remaining_context forbids a fixed max_tokens")
    if config.get("max_tool_calls") is not None and config["max_tool_calls"] < 1:
        raise ValueError("OpenCode max_tool_calls must be positive")
    reserve = config.get("compaction_reserve_tokens")
    if reserve is not None and context is not None and reserve >= context:
        raise ValueError("compaction_reserve_tokens must be smaller than context_limit")
    if (
        output is not None
        and config.get("max_tokens") is not None
        and config["max_tokens"] > output
    ):
        raise ValueError("OpenCode max_tokens must not exceed output_limit")
    if context is not None:
        if "output_limit" in config and output is None:
            raise ValueError("OpenCode output_limit cannot be null with context_limit")
        default_output = config.get("max_tokens") or 32000
        if not 0 < (output or default_output) < context:
            raise ValueError(
                "OpenCode requires 0 < output_limit < context_limit (including defaults)"
            )


def _validate_memory(config, mode):
    persistent = config.get("persistent_memory", False)
    for key in (
        "memory_freeze",
        "oracle_feedback",
        "compact_after_task",
    ):
        if config.get(key) and not persistent:
            raise ValueError(f"OpenCode {key} requires persistent_memory=true")
    if config.get("compact_after_task") and (
        mode != "docker" or config.get("fresh_session")
    ):
        raise ValueError("compact_after_task requires Docker and fresh_session=false")
    if config.get("memory_freeze") and (mode == "host" or config.get("fresh_session")):
        raise ValueError("memory_freeze requires a controller and fresh_session=false")
    if config.get("strict_memory") and not config.get("memory_enabled", persistent):
        raise ValueError("strict_memory requires memory_enabled=true")
    if "memory_enabled" in config and not config.get("strict_memory"):
        raise ValueError(
            "memory_enabled only controls the strict_memory check; use persistent_memory for session state"
        )
    scope = config.get("memory_scope", "")
    if scope not in {"", "intra_task", "cross_sample", "cross_task"}:
        raise ValueError(
            "OpenCode memory_scope must be intra_task, cross_sample or cross_task"
        )
    if scope and persistent != (scope != "intra_task"):
        raise ValueError("OpenCode memory_scope conflicts with persistent_memory")


def _validate_permission(config):
    if "permission" not in config:
        return
    permissions = config["permission"]
    if not isinstance(permissions, dict) or not permissions:
        raise ValueError("OpenCode permission must be a nonempty tool-action mapping")
    for tool, action in permissions.items():
        if not isinstance(tool, str) or not tool:
            raise ValueError("OpenCode permission requires nonempty tool names")
        values = action.values() if isinstance(action, dict) and action else [action]
        if isinstance(action, dict) and any(
            not isinstance(pattern, str) or not pattern for pattern in action
        ):
            raise ValueError("OpenCode permission patterns must be nonempty strings")
        if any(
            not isinstance(value, str) or value not in {"allow", "deny", "ask"}
            for value in values
        ):
            raise ValueError("OpenCode permission actions must be allow, deny or ask")
