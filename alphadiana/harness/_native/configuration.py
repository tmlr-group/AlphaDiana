"""Validate native harness configuration and candidate content before execution."""

from __future__ import annotations

import hashlib
import math
import re
import sys
from collections.abc import Mapping
from pathlib import Path, PurePosixPath

from alphacore.storage import read_bytes

from alphadiana.harness._native.process import validate_process_settings

IMAGE = re.compile(r"(?:sha256:|[^\s]+@sha256:)[0-9a-f]{64}$")
AGENTS = frozenset({"pi", "deepseek_harness"})
PI_THINKING_LEVELS = frozenset(
    {"off", "minimal", "low", "medium", "high", "xhigh", "max"}
)
# Pi provider API types: chat/completions (default) or the Responses API, which hosted
# reasoning models need for function tools together with reasoning effort.
DEFAULT_MODEL_API = "openai-completions"
MODEL_APIS = (DEFAULT_MODEL_API, "openai-responses")
FIELDS = frozenset(
    {
        "image",
        "model",
        "api_base",
        "api_key",
        "system_prompt",
        "timeout",
        "max_tokens",
        "runtime_settings",
        "token_budget_notice",
        "progress_logging",
        "context_window",
        "model_compat",
        "model_api",
        "thinking_budget",
        "thinking_level_map",
        "presence_penalty",
        "sampling_params",
        "bash_timeout",
        "max_turns",
        "max_model_calls",
        "output_files",
        "max_tool_calls",
        "final_response_retries",
        "reasoning",
        "candidate_root",
        "candidate_entry",
        "candidate_digest",
        "runtime",
        "pi_bin",
        "dsh_python",
        "shell_mode",
        "request_retries",
        "stream_idle_timeout",
        "enable_thinking",
        "process_root",
        "training",
        "tool_session",
        "disable_tools",
        "network_isolation",
        "input_modalities",
        "transient_retry",
        "macos_sandbox",
        "workspace_output_file",
        "_execution_id",
    }
)


def relative_file(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or any(p in {".", ".."} for p in value.split("/"))
        or "\\" in value
    ):
        raise ValueError("Expected a safe relative file path")
    return str(path)


def tree_digest(root: Path) -> str:
    """Hash all retained files/modes; reject symlinks and special files."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Candidate symlinks are forbidden")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("Candidate contains a special file")
        mode = "100755" if path.stat().st_mode & 0o111 else "100644"
        digest.update(
            path.relative_to(root).as_posix().encode() + b"\0" + mode.encode() + b"\0"
        )
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def snapshot_candidate(config: dict, destination: Path) -> None:
    """Admit external candidate bytes once into the agent's private directory."""
    source = Path(config["candidate_root"])
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if path.is_symlink():
            raise ValueError("Candidate symlinks are forbidden")
        target = destination / relative
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            target.chmod(0o755)
        else:
            # The descriptor reader rejects special files and substituted links.
            content = read_bytes(
                source, relative.as_posix(), limit=max(1, path.stat().st_size)
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            target.chmod(0o555 if path.stat().st_mode & 0o111 else 0o444)
    if tree_digest(destination) != config["candidate_digest"]:
        raise ValueError("Candidate content identity differs")


def _validate_sampling_params(value: object) -> None:
    ranges = {"temperature": (0, 2), "top_p": (0, 1)}
    if (
        not isinstance(value, dict)
        or not value
        or set(value) - (set(ranges) | {"top_k"})
    ):
        raise ValueError(
            "sampling_params must set temperature, top_p, or top_k and no other fields"
        )
    for name, bounds in ranges.items():
        if name not in value:
            continue
        item = value[name]
        if (
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not math.isfinite(item)
            or not bounds[0] <= item <= bounds[1]
        ):
            raise ValueError(f"sampling_params.{name} is outside its supported range")
    if "top_k" in value and (
        type(value["top_k"]) is not int or not 1 <= value["top_k"] <= 1000
    ):
        raise ValueError("sampling_params.top_k must be an integer from 1 to 1000")


def validate_config(
    config: dict, *, harness: str = "pi", check_candidate: bool = True
) -> None:
    if (
        "token_budget_notice" in config
        and type(config["token_budget_notice"]) is not bool
    ):
        raise ValueError("token_budget_notice must be boolean")
    if config.get("token_budget_notice") and (
        type(config.get("context_window")) is not int or config["context_window"] < 1
    ):
        raise ValueError("token_budget_notice requires context_window")
    if set(config) - FIELDS:
        raise ValueError("Unsupported native Podman harness configuration fields")
    from .deploy.bridge import (
        output_file_names,
        validate_pi_final_response_retries,
        validate_pi_model_call_budget,
        validate_pi_progress_logging,
        validate_pi_runtime_settings,
    )

    validate_pi_final_response_retries(config, harness)
    validate_pi_model_call_budget(config, harness)
    if "output_files" in config:
        output_file_names(config["output_files"])
    validate_pi_progress_logging(config, harness)
    if "runtime_settings" in config:
        if harness != "pi":
            raise ValueError("runtime_settings is supported only for Pi")
        validate_pi_runtime_settings(config["runtime_settings"], config)
    from .macos_sandbox import validate_settings

    validate_settings(config)
    if "network_isolation" in config:
        # No network in the task container; the host proxies the model and tools.
        if type(config["network_isolation"]) is not bool:
            raise ValueError("network_isolation must be a boolean")
        if config["network_isolation"] and (
            harness != "pi" or config.get("runtime") == "process"
        ):
            raise ValueError("network_isolation applies only to Pi task containers")
        training = config.get("training")
        if (
            config["network_isolation"]
            and training is not None
            and (not isinstance(training, Mapping) or training.get("enabled", True))
        ):
            raise ValueError(
                "network_isolation does not support native training capture"
            )
    if "disable_tools" in config and type(config["disable_tools"]) is not bool:
        raise ValueError("disable_tools must be a boolean")
    if config.get("disable_tools", False):
        if "tool_session" in config:
            raise ValueError("disable_tools cannot be combined with MCP extensions")
        if "macos_sandbox" not in config and {
            "candidate_root",
            "candidate_entry",
            "candidate_digest",
        }.intersection(config):
            raise ValueError(
                "disable_tools cannot be combined with candidate extensions without macos_sandbox"
            )
    if "tool_session" in config:
        if harness != "pi":
            raise ValueError("tool_session is supported only by Pi")
        training = config.get("training")
        if training is not None and (
            not isinstance(training, Mapping) or training.get("enabled", True)
        ):
            raise ValueError(
                "tool_session does not support enabled native training capture"
            )
        from alphadiana.harness.pi.tool_session import validate_tool_session

        tool_session = config["tool_session"]
        validate_tool_session(tool_session)
        if tool_session.get("allow_candidate_extensions", False):
            if (
                config.get("runtime", "podman") != "podman"
                or config.get("network_isolation") is not True
                or tool_session.get("native_tools")
                or tool_session.get("files")
                or type(config.get("max_tool_calls")) is not int
                or config["max_tool_calls"] != tool_session.get("max_calls")
            ):
                raise ValueError(
                    "Candidate MCP composition requires network-isolated Pi Podman, "
                    "public tool grants without bound files or native tools, and matching budgets"
                )
        elif {"candidate_root", "candidate_entry", "candidate_digest"}.intersection(
            config
        ):
            raise ValueError("tool_session and candidate extensions cannot be combined")
        if (
            tool_session.get("native_tools")
            and config.get("runtime", "podman") != "podman"
        ):
            # Host-process Pi would read and run against the host filesystem.
            raise ValueError("tool_session native_tools require the Pi Podman runtime")
    runtime = config.get("runtime", "podman")
    if runtime not in {"podman", "process"}:
        raise ValueError("Native harnesses require Podman or explicit process mode")
    if "workspace_output_file" in config:
        name = config["workspace_output_file"]
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", name
        ):
            raise ValueError("workspace_output_file must be a safe workspace filename")
        if (
            harness != "pi"
            or runtime != "podman"
            or config.get("training") is not None
            or "tool_session" in config
        ):
            raise ValueError(
                "workspace_output_file requires standalone Pi Podman evaluation"
            )
    for field in (
        "shell_mode",
        "request_retries",
        "stream_idle_timeout",
        "enable_thinking",
    ):
        if field in config and harness != "deepseek_harness":
            raise ValueError(f"{field} is supported only by DeepSeek")
    if "enable_thinking" in config:
        if type(config["enable_thinking"]) is not bool:
            raise ValueError("DeepSeek enable_thinking must be a boolean")
        effort = config.get("reasoning")
        if effort is not None and config["enable_thinking"] != (effort != "off"):
            raise ValueError("DeepSeek enable_thinking conflicts with reasoning")
        training = config.get("training")
        if (
            config["enable_thinking"]
            and isinstance(training, Mapping)
            and training.get("enabled", True)
        ):
            raise ValueError("DeepSeek training requires enable_thinking=false")
    if "shell_mode" in config:
        if not isinstance(config["shell_mode"], str) or config["shell_mode"] not in {
            "persistent",
            "subprocess",
        }:
            raise ValueError("DeepSeek shell_mode must be persistent or subprocess")
    if (
        harness == "deepseek_harness"
        and runtime == "process"
        and sys.platform == "darwin"
        and config.get("shell_mode", "persistent") != "subprocess"
    ):
        raise ValueError(
            "Native macOS DeepSeek requires shell_mode=subprocess: its persistent "
            "PTY shell invokes setuid /bin/ps, incompatible with owned execution"
        )
    if runtime == "process":
        if "image" in config:
            raise ValueError("process runtime uses a local executable, not an image")
    else:
        if {"pi_bin", "dsh_python", "process_root"}.intersection(config):
            raise ValueError("local process settings require runtime=process")
        if not isinstance(config.get("image"), str) or not IMAGE.fullmatch(
            config["image"]
        ):
            raise ValueError(
                "image must be an immutable sha256 ID or repository@sha256 digest"
            )
    for field in ("model", "api_base"):
        if not isinstance(config.get(field), str) or not config[field].strip():
            raise ValueError(f"{field} is required")
    timeout = config.get("timeout", 120)
    if timeout is None:
        training = config.get("training")
        standalone_gateway = (
            harness == "deepseek_harness"
            and config.get("model_api") == "openai-completions"
            and config.get("shell_mode", "persistent") == "persistent"
        )
        if (harness != "pi" and not standalone_gateway) or (
            training is not None
            and (
                not isinstance(training, Mapping)
                or training.get("enabled") is not False
            )
        ):
            raise ValueError(
                "timeout=None is supported by Pi or the standalone DeepSeek gateway without "
                "enabled native training capture"
            )
    elif (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be positive and finite")
    if (
        harness == "deepseek_harness"
        and config.get("shell_mode") == "subprocess"
        and timeout * 1000 > 2147483647
    ):
        raise ValueError("subprocess shell timeout exceeds the SDK timer limit")
    if "request_retries" in config and (
        type(config["request_retries"]) is not int
        or not 0 <= config["request_retries"] <= 9007199254740991
    ):
        raise ValueError(
            "request_retries must be a nonnegative JavaScript-safe integer"
        )
    if "stream_idle_timeout" in config:
        idle = config["stream_idle_timeout"]
        if (
            isinstance(idle, bool)
            or not isinstance(idle, (int, float))
            or not math.isfinite(idle)
            or idle <= 0
            or idle * 1000 > 2147483647
            or (timeout is not None and idle > timeout)
        ):
            raise ValueError(
                "stream_idle_timeout must be positive and within the task timeout"
            )
    if "max_tokens" in config and (
        type(config["max_tokens"]) is not int or config["max_tokens"] < 1
    ):
        raise ValueError("max_tokens must be a positive integer")
    if harness == "deepseek_harness":
        if "model_api" in config and config["model_api"] != "openai-completions":
            raise ValueError(
                "DeepSeek model_api supports openai-completions or its native default"
            )
        if (
            "context_window" in config
            and config.get("model_api") != "openai-completions"
        ):
            raise ValueError(
                "DeepSeek context_window requires the openai-completions route"
            )
        if config.get("model_api") == "openai-completions" and (
            "stream_idle_timeout" in config
            or "enable_thinking" in config
            or "training" in config
        ):
            raise ValueError(
                "DeepSeek Messages options cannot configure the OpenAI-compatible route"
            )
    for field in (
        "presence_penalty",
        "sampling_params",
        "model_compat",
        "thinking_budget",
        "thinking_level_map",
    ):
        if harness != "pi" and field in config:
            raise ValueError(f"{field} is supported only by Pi")
    if "model_api" in config:
        if config["model_api"] not in MODEL_APIS:
            raise ValueError(f"model_api must be one of {list(MODEL_APIS)}")
        if config["model_api"] != DEFAULT_MODEL_API and "runtime_settings" in config:
            # Runtime settings rewrite OpenAI chat payloads (vLLM /tokenize budgets).
            raise ValueError("runtime_settings require model_api openai-completions")
    if "context_window" in config and (
        type(config["context_window"]) is not int or config["context_window"] <= 0
    ):
        raise ValueError("context_window must be a positive integer")
    if "presence_penalty" in config:
        penalty = config["presence_penalty"]
        if (
            isinstance(penalty, bool)
            or not isinstance(penalty, (int, float))
            or not math.isfinite(penalty)
            or not -2 <= penalty <= 2
        ):
            raise ValueError(
                "presence_penalty must be a finite number between -2 and 2"
            )
    if "sampling_params" in config:
        _validate_sampling_params(config["sampling_params"])
    if "bash_timeout" in config:
        budget = config["bash_timeout"]
        if (
            type(budget) is not int
            or budget <= 0
            or (timeout is not None and budget >= timeout)
        ):
            raise ValueError("bash_timeout must be a positive integer below timeout")
        if harness not in {"pi", "deepseek_harness"} or runtime != "podman":
            raise ValueError("bash_timeout requires a Pi or DeepSeek Podman image")
    if "input_modalities" in config:
        modalities = config["input_modalities"]
        if (
            harness != "pi"
            or not isinstance(modalities, list)
            or len(set(modalities)) != len(modalities)
            or not set(modalities) <= {"text", "image"}
            or "text" not in modalities
        ):
            raise ValueError(
                "input_modalities is a Pi model setting: unique values from "
                "['text', 'image'] including 'text'"
            )
    if "transient_retry" in config:
        retry = config["transient_retry"]
        number = (int, float)
        runtime_retries = (config.get("runtime_settings") or {}).get(
            "transient_retries"
        )
        if (
            harness != "pi"
            or not isinstance(retry, dict)
            or set(retry) != {"max_retries", "base_delay_s", "max_delay_s"}
            or type(retry["max_retries"]) is not int
            or not 0 <= retry["max_retries"] <= 10
            or type(retry["base_delay_s"]) not in number
            or not 0 < retry["base_delay_s"] <= 60
            or type(retry["max_delay_s"]) not in number
            or not retry["base_delay_s"] <= retry["max_delay_s"] <= 300
            or (runtime_retries is not None and runtime_retries != retry["max_retries"])
        ):
            raise ValueError(
                "transient_retry is a Pi setting: max_retries 0-10 (equal to "
                "runtime_settings.transient_retries when both are set), "
                "0 < base_delay_s <= max_delay_s <= 300"
            )
    if "max_turns" in config and (
        type(config["max_turns"]) is not int or config["max_turns"] < 1
    ):
        raise ValueError("max_turns must be a positive integer")
    if "max_tool_calls" in config and (
        harness not in {"pi", "deepseek_harness"}
        or "max_turns" not in config
        or type(config["max_tool_calls"]) is not int
        or config["max_tool_calls"] < 1
        or config.get("disable_tools")
        or config.get("training") is not None
    ):
        raise ValueError(
            "max_tool_calls requires enabled tools, explicit max_turns and a standalone native solver"
        )
    if "system_prompt" in config and not isinstance(config["system_prompt"], str):
        raise ValueError("system_prompt must be a string")
    if "reasoning" in config and (
        not isinstance(config["reasoning"], str) or not config["reasoning"]
    ):
        raise ValueError("reasoning must be a nonempty string")
    if "reasoning" in config and "training" in config:
        raise ValueError("reasoning and training cannot be enabled together")
    if harness == "pi":
        _validate_pi_thinking(config)
    if "training" in config:
        # Keep the optional HTTP client and training contract out of ordinary
        # native imports.  Native SFT/GRPO runs opt in explicitly and require
        # the pinned AlphaDiana agent extra at runtime.
        from alphadiana.harness.capture.records import validate_training_config

        validate_training_config(config["training"])
        if (
            config["training"] is not None
            and config["training"].get("enabled", True)
            and ({"presence_penalty", "sampling_params"} & set(config))
        ):
            raise ValueError(
                "presence_penalty cannot be combined with enabled training; "
                "native capture owns the sampling policy"
            )
    if "_execution_id" in config and not re.fullmatch(
        r"[0-9a-f]{32}", config["_execution_id"]
    ):
        raise ValueError("Invalid private execution identifier")
    source = {"candidate_root", "candidate_entry", "candidate_digest"}
    if source.intersection(config):
        if not source.issubset(config):
            raise ValueError("Candidate requires root, entry and digest together")
        entry = relative_file(config["candidate_entry"])
        root = Path(config["candidate_root"])
        if not root.is_dir() or root.is_symlink() or not (root / entry).is_file():
            raise ValueError("Candidate root/entry is unavailable")
        if not re.fullmatch(r"[0-9a-f]{64}", config["candidate_digest"]) or (
            check_candidate and tree_digest(root) != config["candidate_digest"]
        ):
            raise ValueError("Candidate content identity differs")
        if entry.endswith(".json"):
            if harness != "pi":
                raise ValueError("Full harness bundles are supported only by Pi")
            from alphadiana.harness._native.deploy.pi_bundle import validate_bundle

            validate_bundle(root, entry)
    if runtime == "process":
        # Diagnose invalid settings before the platform capability gate. This
        # preserves actionable Pi-specific errors on an unsupported host too.
        validate_process_settings(config, "pi_bin" if harness == "pi" else "dsh_python")


def _validate_pi_thinking(config: dict) -> None:
    """Validate Pi-native model mappings before starting a process or container."""
    level = config.get("reasoning")
    if level is not None and level not in PI_THINKING_LEVELS:
        raise ValueError("Unknown Pi reasoning level")
    mapping = config.get("thinking_level_map", {})
    if (
        not isinstance(mapping, dict)
        or set(mapping) - PI_THINKING_LEVELS
        or any(
            v is not None and (not isinstance(v, str) or not v)
            for v in mapping.values()
        )
    ):
        raise ValueError("thinking_level_map must map known levels to strings or null")
    if level in mapping and mapping[level] is None:
        raise ValueError("Requested reasoning level is disabled by thinking_level_map")

    compat = config.get("model_compat", {})
    if not isinstance(compat, dict) or set(compat) - {
        "supportsDeveloperRole",
        "supportsReasoningEffort",
        "thinkingFormat",
        "chatTemplateKwargs",
        "thinkingTokenBudgetField",
    }:
        raise ValueError("Unsupported model_compat settings")
    for key in ("supportsDeveloperRole", "supportsReasoningEffort"):
        if key in compat and type(compat[key]) is not bool:
            raise ValueError(f"model_compat.{key} must be boolean")
    if "thinkingFormat" in compat and (
        not isinstance(compat["thinkingFormat"], str)
        or compat["thinkingFormat"] not in {"qwen-chat-template", "chat-template"}
    ):
        raise ValueError("Unsupported model_compat.thinkingFormat")
    if "chatTemplateKwargs" in compat:
        kwargs = compat["chatTemplateKwargs"]
        if compat.get("thinkingFormat") != "chat-template" or not isinstance(
            kwargs, dict
        ):
            raise ValueError(
                "chatTemplateKwargs requires a mapping and thinkingFormat=chat-template"
            )
        for key, value in kwargs.items():
            if not isinstance(key, str):
                raise ValueError("chatTemplateKwargs keys must be strings")
            if isinstance(value, dict):
                if (
                    set(value) - {"$var", "omitWhenOff"}
                    or not isinstance(value.get("$var"), str)
                    or value["$var"] not in {"thinking.enabled", "thinking.effort"}
                    or (
                        "omitWhenOff" in value
                        and type(value["omitWhenOff"]) is not bool
                    )
                ):
                    raise ValueError("Unsupported chatTemplateKwargs variable")
            elif not isinstance(value, (str, bool, int, float, type(None))) or (
                isinstance(value, float) and not math.isfinite(value)
            ):
                raise ValueError(
                    "chatTemplateKwargs values must be finite scalars or variables"
                )
    if "thinkingTokenBudgetField" in compat:
        field = compat["thinkingTokenBudgetField"]
        if (
            not isinstance(field, str)
            or not field.isidentifier()
            or field
            in {
                "model",
                "messages",
                "max_tokens",
                "max_completion_tokens",
                "reasoning_effort",
                "chat_template_kwargs",
                "tools",
                "tool_choice",
                "stream",
                "stream_options",
                "temperature",
                "top_p",
                "top_k",
                "min_p",
                "presence_penalty",
                "frequency_penalty",
                "stop",
                "seed",
                "n",
                "logprobs",
                "top_logprobs",
                "response_format",
            }
        ):
            raise ValueError(
                "thinkingTokenBudgetField must name a non-conflicting request field"
            )
    if "thinking_budget" in config:
        budget = config["thinking_budget"]
        if type(budget) is not int or not 0 < budget < config.get("max_tokens", 4096):
            raise ValueError(
                "thinking_budget must be positive and leave final-output token space"
            )
        if level is None or level == "off":
            raise ValueError("thinking_budget requires an enabled reasoning level")
        if not compat.get("thinkingTokenBudgetField"):
            raise ValueError(
                "thinking_budget requires an explicit model_compat budget mapping"
            )
