"""Solver driver for disposable containers or explicit trusted host processes.

Pi final-message extraction follows the role/content approach in Diana PR #78
(198d4db0638a69e57a6de16cf2898ab3420cbe2a), generalized without Harbor/TB2.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

PHASE = "initialization"

OUTPUT_FILE_BYTES = 1024 * 1024
OUTPUT_TOTAL_BYTES = 4 * OUTPUT_FILE_BYTES


def output_file_names(names):
    """Validate explicit, bounded UTF-8 artifact exports before runtime launch."""
    if not isinstance(names, list) or len(names) > 16:
        raise ValueError("output_files must be a list of at most 16 relative paths")
    if any(
        not isinstance(name, str)
        or not name
        or "\0" in name
        or "\\" in name
        or name.startswith("/")
        or any(p in {"", ".", ".."} for p in name.split("/"))
        for name in names
    ) or len(set(names)) != len(names):
        raise ValueError("output_files requires unique safe relative paths")
    return names


def collect_output_files(work, names):
    """Read only declared regular files, with no symlink traversal or FIFO reads."""
    names = output_file_names(names)
    files, missing = {}, []
    total = 0
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    for name in names:
        parent = os.open(work, directory_flags)
        fd = None
        try:
            parts = name.split("/")
            for part in parts[:-1]:
                child = os.open(part, directory_flags, dir_fd=parent)
                os.close(parent)
                parent = child
            fd = os.open(
                parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
            )
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Output must be a regular file without hard links")
            if info.st_size > OUTPUT_FILE_BYTES:
                raise ValueError("Output file exceeds byte limit")
            chunks = []
            size = 0
            while True:
                chunk = os.read(fd, min(65536, OUTPUT_FILE_BYTES + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > OUTPUT_FILE_BYTES:
                    raise ValueError("Output file exceeds byte limit")
            total += size
            if total > OUTPUT_TOTAL_BYTES:
                raise ValueError("Combined output files exceed byte limit")
            files[name] = b"".join(chunks).decode("utf-8")
        except FileNotFoundError:
            missing.append(name)
        finally:
            if fd is not None:
                os.close(fd)
            os.close(parent)
    return files, missing


def validate_pi_model_call_budget(config, harness="pi"):
    """A hard provider-request cap; retries/compaction would bypass its count."""
    if "max_model_calls" not in config:
        return None
    value = config["max_model_calls"]
    if harness != "pi" or type(value) is not int or value < 1:
        raise ValueError("max_model_calls requires Pi and a positive integer")
    if "runtime_settings" in config:
        raise ValueError("max_model_calls cannot be combined with runtime_settings")
    return value


def validate_pi_model_call_receipt(receipt, limit):
    """Both bridge and host require evidence that an explicit cap was enforced."""
    if (
        not isinstance(receipt, dict)
        or receipt.get("max_model_calls") != limit
        or type(receipt.get("started_calls")) is not int
        or not 1 <= receipt["started_calls"] <= limit
        or type(receipt.get("exhausted")) is not bool
        or (receipt["exhausted"] and receipt["started_calls"] != limit)
    ):
        raise RuntimeError(
            "Pi model budget extension did not provide valid usage evidence"
        )


def validate_pi_runtime_settings(value, config):
    """One strict authority for the host validator and container request policy."""
    optional = {"tokenize_timeout_s", "tokenize_retries"}
    if not isinstance(value, dict) or set(value) - optional != {
        "context_window",
        "output_budget",
        "sampling",
        "reasoning",
        "compaction",
        "transient_retries",
    }:
        raise ValueError("Invalid Pi runtime_settings fields")
    window = value["context_window"]
    if "sampling_params" in config:
        raise ValueError(
            "runtime_settings and sampling_params are conflicting sampling authorities"
        )
    if type(window) is not int or window <= 0 or window != config.get("context_window"):
        raise ValueError("runtime_settings context window must match the model")
    if (
        value["output_budget"] != "remaining_context"
        or config.get("max_tokens") is not None
    ):
        raise ValueError("remaining_context runtime forbids a fixed max_tokens")
    if value["reasoning"] != config.get("reasoning") or value["reasoning"] not in {
        "low",
        "medium",
        "high",
        "xhigh",
    }:
        raise ValueError("runtime_settings reasoning must match the model")
    training = config.get("training")
    if (
        "thinking_budget" in config
        or (config.get("model_compat") or {}).get("thinkingTokenBudgetField")
        is not None
        or training is not None
        and (not isinstance(training, dict) or training.get("enabled", True))
    ):
        raise ValueError(
            "Dynamic context runtime forbids fixed thinking budgets and training capture"
        )
    sampling = value["sampling"]
    required_sampling = {"temperature", "top_p", "seed"}
    if (
        not isinstance(sampling, dict)
        or not required_sampling <= set(sampling)
        or set(sampling) - (required_sampling | {"top_k"})
    ):
        raise ValueError(
            "runtime sampling requires temperature, top_p and seed; only top_k is optional"
        )
    if "top_k" in sampling and (
        type(sampling["top_k"]) is not int or not 1 <= sampling["top_k"] <= 1000
    ):
        raise ValueError("runtime sampling.top_k must be an integer from 1 to 1000")
    if (
        type(sampling["temperature"]) not in (int, float)
        or not 0 <= sampling["temperature"] <= 2
    ):
        raise ValueError("Invalid runtime temperature")
    if type(sampling["top_p"]) not in (int, float) or not 0 < sampling["top_p"] <= 1:
        raise ValueError("Invalid runtime top_p")
    if type(sampling["seed"]) is not int or not 0 <= sampling["seed"] <= 2**53 - 1:
        raise ValueError("Invalid runtime seed")
    compact = value["compaction"]
    if not isinstance(compact, dict) or set(compact) != {
        "enabled",
        "reserve_tokens",
        "keep_recent_tokens",
    }:
        raise ValueError("Invalid runtime compaction settings")
    if type(compact["enabled"]) is not bool or any(
        type(compact[key]) is not int or compact[key] <= 0
        for key in ("reserve_tokens", "keep_recent_tokens")
    ):
        raise ValueError("Invalid compaction token values")
    if compact["reserve_tokens"] + compact["keep_recent_tokens"] >= window:
        raise ValueError("Compaction must leave room for retained context")
    if (
        type(value["transient_retries"]) is not int
        or not 0 <= value["transient_retries"] <= 10
    ):
        raise ValueError("transient_retries must be an integer from 0 to 10")
    if "tokenize_retries" in value and (
        type(value["tokenize_retries"]) is not int
        or not 0 <= value["tokenize_retries"] <= 10
    ):
        raise ValueError("tokenize_retries must be an integer from 0 to 10")
    timeout = value.get("tokenize_timeout_s")
    if timeout is not None and (
        type(timeout) not in (int, float)
        or not math.isfinite(timeout)
        or not 0 < timeout <= (2**31 - 1) / 1000
    ):
        raise ValueError("tokenize_timeout_s must be a positive number of seconds")
    return value


def _pi_sdk_root(executable):
    for parent in Path(executable).resolve().parents:
        manifest = parent / "package.json"
        if manifest.is_file():
            info = json.loads(manifest.read_text())
            if info.get("name") == "@earendil-works/pi-coding-agent":
                if info.get("version") != "1.5.0":
                    raise ValueError("runtime_settings requires pinned Pi1.5.0")
                return parent
    raise ValueError("Cannot locate pinned Pi SDK from pi_bin")


def pi_compaction_settings(context_window):
    # The reserve only sets when compaction starts; Pi sizes the summary request
    # from the model's output limit. Keep Pi's default rather than scaling it.
    reserve = 16384
    if type(context_window) is not int or context_window <= 0:
        raise ValueError("context_window must be a positive integer")
    return {
        "enabled": True,
        "reserveTokens": reserve,
        "keepRecentTokens": max(0, min(20000, (context_window - reserve) // 2)),
    }


def text_blocks(content, kind="text"):
    if isinstance(content, str):
        return content if kind == "text" else ""
    return "\n".join(
        str(block.get(kind, ""))
        for block in content
        if isinstance(block, dict) and block.get("type") == kind
    )


class PiContextExhausted(RuntimeError):
    """A counted prompt no longer fits although shared compaction is enabled.

    Reported as the method's own context stop.
    """

    def __init__(self, context_exhaustion, model_input, retry_policy):
        super().__init__(
            "Pi prompt exhausted the context window after compaction; "
            "no partial answer accepted"
        )
        self.context_exhaustion = context_exhaustion
        self.model_input = model_input
        self.retry_policy = retry_policy


def _context_exhaustion(stderr, runtime_settings):
    """The auditable exhaustion record, or None when compaction is not enabled."""
    compaction = (runtime_settings or {}).get("compaction") or {}
    if compaction.get("enabled") is not True:
        return None
    records = [
        line.removeprefix("DIANA_RUNTIME_CONTEXT_EXHAUSTED ")
        for line in stderr.splitlines()
        if line.startswith("DIANA_RUNTIME_CONTEXT_EXHAUSTED ")
    ]
    try:
        record = json.loads(records[-1])
    except (IndexError, ValueError):
        return None
    window = runtime_settings["context_window"]
    count = record.get("prompt_tokens") if isinstance(record, dict) else None
    if (
        type(count) is not int
        or record.get("context_window") != window
        or count < window
    ):
        return None
    return {
        "prompt_tokens": count,
        "context_window": window,
        "compaction": dict(compaction),
    }


class PiThinkingBudgetRuntimeError(ValueError):
    """A requested numeric budget cannot be safely configured for this Pi."""

    def __init__(self, message, version=None):
        super().__init__(message)
        self.version = version


def _check_pi_thinking_budget_runtime(executable, timeout):
    requirement = (
        "thinking_budget requires Pi >= 0.85.1 with thinkingTokenBudgetField support; "
        "install a compatible Pi or omit thinking_budget"
    )
    try:
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10 if timeout is None else min(10, timeout),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PiThinkingBudgetRuntimeError(
            f"Cannot verify Pi version at {executable}; {requirement}"
        ) from exc
    version = result.stdout.strip()
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\+[0-9A-Za-z.-]+)?", version)
    if match is None or tuple(map(int, match.groups())) < (0, 85, 1):
        raise PiThinkingBudgetRuntimeError(
            f"Unsupported Pi version {version[:100]!r} at {executable}; {requirement}",
            version=(
                version
                if re.fullmatch(
                    r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?", version
                )
                else None
            ),
        )


def validate_pi_final_response_retries(config, harness="pi"):
    """Opt-in delivery recovery must stay within the ordinary turn budget."""
    retries = config.get("final_response_retries", 0)
    if type(retries) is not int or not 0 <= retries <= 2:
        raise ValueError("final_response_retries must be an integer between 0 and 2")
    if retries:
        if (
            harness != "pi"
            or type(config.get("max_turns")) is not int
            or config["max_turns"] < 1
        ):
            raise ValueError(
                "final_response_retries requires Pi with explicit max_turns"
            )
        training = config.get("training")
        if training is not None and (
            not isinstance(training, dict) or training.get("enabled", True)
        ):
            raise ValueError(
                "final_response_retries is not supported with native training capture"
            )
    return retries


def validate_pi_progress_logging(config, harness="pi"):
    enabled = config.get("progress_logging", False)
    if type(enabled) is not bool:
        raise ValueError("progress_logging must be a boolean")
    if "progress_logging" in config and harness != "pi":
        raise ValueError("progress_logging is supported only for Pi")
    if enabled and config.get("runtime", "podman") != "podman":
        raise ValueError(
            "Live progress_logging requires the protected Podman log spool"
        )
    return enabled


def _socket_route(path):
    """Serve one mounted host unix socket on this container's own loopback.

    An isolated container has no network; Pi and its extension still speak HTTP.
    """
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(64)

    def pipe(source, target):
        try:
            while data := source.recv(65536):
                target.sendall(data)
        except OSError:
            pass
        finally:
            for side in (source, target):
                try:
                    side.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def serve():
        while True:
            client, _ = listener.accept()
            try:
                upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                upstream.connect(path)
            except OSError:
                client.close()
                continue
            for pair in ((client, upstream), (upstream, client)):
                threading.Thread(target=pipe, args=pair, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname()[1]


def _isolated_routes(request):
    """Point the model and tool endpoints at the container-local socket routes."""
    from urllib.parse import urlsplit, urlunsplit

    isolation = request["isolation"]
    config = dict(request["config"])
    base = urlsplit(config["api_base"])
    port = _socket_route(isolation["model_socket"])
    config["api_base"] = urlunsplit(
        base._replace(scheme="http", netloc=f"127.0.0.1:{port}")
    )
    request = {**request, "config": config}
    if request.get("tool_session") is not None:
        port = _socket_route(isolation["tool_socket"])
        request["tool_session"] = {
            **request["tool_session"],
            "endpoint": f"http://127.0.0.1:{port}",
        }
    return request


def pi_run(request):
    global PHASE
    isolated = request.get("isolation") is not None
    if isolated:
        request = _isolated_routes(request)
    config = request["config"]
    final_response_retries = validate_pi_final_response_retries(config)
    progress_logging = validate_pi_progress_logging(config)
    max_model_calls = validate_pi_model_call_budget(config)
    runtime_settings = config.get("runtime_settings")
    if runtime_settings is not None:
        validate_pi_runtime_settings(runtime_settings, config)
    timeout = config.get("timeout", 120)
    home = Path(os.environ["HOME"]) / ".pi" / "agent"
    home.mkdir(parents=True, exist_ok=True)
    bundle_loader = None
    if str(config.get("candidate_entry", "")).endswith(".json"):
        if __package__:
            from .pi_bundle import prepare_bundle
        else:
            from pi_bundle import prepare_bundle
        entry = config["candidate_entry"]
        manifest_path = Path(config.get("candidate_path", "/candidate/" + entry))
        root = manifest_path
        for _ in Path(entry).parts:
            root = root.parent
        sdk = _pi_sdk_root(config.get("pi_bin", "/opt/pi/node_modules/.bin/pi"))
        manifest, bundle_loader = prepare_bundle(root, entry, sdk, home)
        # Pinned images may expose a bundled CLI that embeds the SDK modules.
        # Use the same installed release's source entrypoint so local overrides
        # affect the code actually executed, rather than unused dist files.
        source_cli = sdk / "dist" / "cli.js"
        if not source_cli.is_file():
            raise ValueError("Pi harness bundles require the installed source CLI")
        prompt = (root / manifest["system_prompt"]).read_text(encoding="utf-8")
        original = config.get("system_prompt", "Solve the task using available tools.")
        config = {
            **config,
            "candidate_path": str(root / manifest["extension"]),
            "pi_bin": str(source_cli),
            "system_prompt": (original + ("\n\n" + prompt if prompt else ""))
            if manifest["system_prompt_mode"] == "append"
            else prompt,
        }
    model = {
        "id": config["model"],
        "name": config["model"],
        "reasoning": bool(config.get("reasoning")),
        # Without "image" Pi drops every image block before the model request.
        "input": list(config.get("input_modalities", ["text"])),
        "contextWindow": config.get("context_window", 128000),
        "maxTokens": config["context_window"]
        if runtime_settings
        else config.get("max_tokens", 4096),
        "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
    }
    sampling = {}
    if "presence_penalty" in config:
        sampling["presence_penalty"] = config["presence_penalty"]
    if "sampling_params" in config:
        sampling.update(config["sampling_params"])
    if sampling:
        model["samplingParams"] = sampling
    if "model_compat" in config:
        model["compat"] = config["model_compat"]
    if "thinking_level_map" in config:
        model["thinkingLevelMap"] = config["thinking_level_map"]
    settings_path = home / "settings.json"
    settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    if not isinstance(settings, dict):
        raise ValueError("Pi settings.json must contain an object")
    # Buffered tool arguments can leave an otherwise healthy local model stream
    # silent longer than Pi's default idle timeout. Honor a configured task
    # deadline, or use Pi's supported disabled idle setting for an unbounded run.
    settings.setdefault(
        "httpIdleTimeoutMs", 0 if timeout is None else max(1, int(timeout * 1000))
    )
    if runtime_settings:
        compact = runtime_settings["compaction"]
        settings["compaction"] = {
            "enabled": compact["enabled"],
            "reserveTokens": compact["reserve_tokens"],
            "keepRecentTokens": compact["keep_recent_tokens"],
        }
        settings["retry"] = {
            "enabled": True,
            "maxRetries": runtime_settings["transient_retries"],
            "baseDelayMs": 1000,
            "provider": {"maxRetries": 0},
        }
    elif "context_window" in config:
        settings.setdefault(
            "compaction",
            pi_compaction_settings(model["contextWindow"]),
        )
    if "transient_retry" in config:
        # Pi retries 429/5xx and transport errors at the agent turn: delays are
        # base * 2^(attempt-1), capped. The SDK's own retries are disabled so
        # this one policy is the whole budget and every retry is a Pi event.
        retry = config["transient_retry"]
        settings["retry"] = {
            "enabled": True,
            "maxRetries": retry["max_retries"],
            "baseDelayMs": int(retry["base_delay_s"] * 1000),
            "maxAgentDelayMs": int(retry["max_delay_s"] * 1000),
            "provider": {"maxRetries": 0},
        }
    training = config.get("training")
    if training is not None and training.get("enabled", True):
        # Compaction makes additional model calls and rewrites context outside
        # the captured trajectory. Training must preserve its exact prefix and
        # call budget, including after the final assistant response.
        compaction = settings.setdefault("compaction", {})
        if not isinstance(compaction, dict):
            raise ValueError("Pi settings.compaction must contain an object")
        compaction["enabled"] = False
    if max_model_calls is not None:
        # Every provider request must pass the counted hook exactly once.
        settings["compaction"] = {"enabled": False}
        settings["retry"] = {"enabled": False, "provider": {"maxRetries": 0}}
    if "thinking_budget" in config:
        budgets = settings.setdefault("thinkingBudgets", {})
        if not isinstance(budgets, dict):
            raise ValueError("Pi settings.thinkingBudgets must contain an object")
        # Pi reads xhigh's numeric budget from the high key, independently of effort.
        level = "high" if config["reasoning"] == "xhigh" else config["reasoning"]
        budgets[level] = config["thinking_budget"]
        # Check the executable actually selected by this runtime, including in
        # rebuilt containers. Older Pi silently ignores the configured mapping.
        started = time.monotonic()
        _check_pi_thinking_budget_runtime(
            config.get("pi_bin", "/opt/pi/node_modules/.bin/pi"), timeout
        )
        if timeout is not None:
            timeout = max(0, timeout - (time.monotonic() - started))
    if "bash_timeout" in config:
        if not Path("/usr/bin/timeout").is_file() or not Path("/bin/bash").is_file():
            raise ValueError("bash_timeout requires GNU timeout and bash in the image")
        # Pi receives exit 124 as a tool failure and can continue the episode.
        # GNU timeout terminates the shell's process group, including children.
        shell = home / "bounded-bash"
        shell.write_text(
            "#!/bin/sh\nexec /usr/bin/timeout --verbose --kill-after=5s "
            f'{config["bash_timeout"]}s /bin/bash "$@"\n'
        )
        shell.chmod(0o700)
        settings["shellPath"] = str(shell)
    if settings:
        settings_path.write_text(json.dumps(settings))
    (home / "models.json").write_text(
        json.dumps(
            {
                "providers": {
                    "diana": {
                        "baseUrl": config["api_base"],
                        "api": config.get("model_api", "openai-completions"),
                        # Isolated: the per-task proxy token, never a model key,
                        # and nothing in the environment that bash inherits.
                        "apiKey": config["api_key"]
                        if isolated
                        else "$DIANA_MODEL_API_KEY",
                        "models": [model],
                    }
                }
            }
        )
    )
    environment = {
        **os.environ,
        "PI_CODING_AGENT_DIR": str(home),
        "PI_OFFLINE": "1",
        "PI_TELEMETRY": "0",
    }
    if bundle_loader is not None:
        environment["NODE_OPTIONS"] = (
            environment.get("NODE_OPTIONS", "")
            + " --experimental-loader="
            + json.dumps(bundle_loader.resolve().as_uri())
        ).strip()
    if not isolated:
        environment["DIANA_MODEL_API_KEY"] = config.get("api_key", "keyless")
    command = [
        config.get("pi_bin", "/opt/pi/node_modules/.bin/pi"),
        "--mode",
        "json",
        "--print",
        "--no-session",
        "--no-extensions",
        "--no-skills",
        "--no-prompt-templates",
        "--no-themes",
        "--no-approve",
        "--provider",
        "diana",
        "--model",
        config["model"],
        "--system-prompt",
        config.get("system_prompt", "Solve the task using available tools."),
    ]
    if config.get("disable_tools", False):
        command += ["--no-tools"]
    if "reasoning" in config:
        command += ["--thinking", config["reasoning"]]
    client = request.get("tool_session")
    candidate_mcp = client is not None and client.get("disable_builtin_tools") is True
    if client is not None:
        if candidate_mcp:
            command.append("--no-builtin-tools")
        command += ["--extension", client["extension_path"]]
        environment["DIANA_MCP_TOOL_SESSION"] = json.dumps(client)
    runtime_extension = home / "runtime-settings.mjs"
    module = Path(__file__).with_name("pi_runtime.mjs").resolve().as_uri()
    sdk = (
        str(_pi_sdk_root(config.get("pi_bin", "/opt/pi/node_modules/.bin/pi")))
        if runtime_settings
        else None
    )
    runtime_extension.write_text(
        f"import policy from {json.dumps(module)};\n"
        f"export default async function(pi) {{ await policy(pi, "
        f"{json.dumps(runtime_settings)}, {json.dumps(sdk)}); }}\n"
    )
    if "candidate_entry" in config:
        command += [
            "--extension",
            config.get("candidate_path", "/candidate/" + config["candidate_entry"]),
        ]
    if runtime_extension is not None:
        command += ["--extension", str(runtime_extension)]
    # Each solve gets its own marker so concurrent or repeated calls cannot
    # mistake an earlier turn-limit termination for the current one.
    run_id = uuid.uuid4().hex
    budget_file = home / f"turn-budget-{run_id}.json"
    tool_budget_file = home / f"tool-budget-{run_id}.json"
    delivery_file = home / f"final-response-{run_id}.json"
    extension = None
    if "max_turns" in config:
        extension = home / f"turn-budget-{run_id}.mjs"
        deadline_ms = request.get("deadline_unix_ms")
        if timeout is not None:
            local_deadline = (time.time() + timeout) * 1000
            deadline_ms = (
                local_deadline
                if deadline_ms is None
                else min(deadline_ms, local_deadline)
            )
        # Ephemeral context messages would violate native training capture's
        # exact-prefix and tool-result contracts. Keep that path unchanged.
        remind = training is None or not training.get("enabled", True)
        extension.write_text(
            f"""import {{ writeFileSync }} from 'node:fs';
export default function(pi) {{
  const maxTurns = {config["max_turns"]};
  const maxTools = {json.dumps(config.get("max_tool_calls"))};
  const deadlineMs = {json.dumps(deadline_ms, allow_nan=False)};
  let turns = 0;
  let lastStopReason;
  let deliveryRetries = 0;
  let admitted = 0;
  let denied = 0;
  const guardNextTurn = (_event, ctx) => {{
    if (turns < maxTurns) return;
    // Keep a failed last request an execution failure. A budget marker selects
    // the last completed assistant message in the host's result projection.
    if (lastStopReason !== 'error' && lastStopReason !== 'aborted') {{
      writeFileSync({json.dumps(str(budget_file))}, JSON.stringify({{
        max_turns: maxTurns, completed_turns: turns, termination_reason: 'max_turns',
        ...(lastStopReason === 'stop' ? {{preserved_final_stop: true}} : {{}})
      }}));
    }}
    ctx.abort();
  }};
  pi.on('agent_start', guardNextTurn);
  pi.on('turn_start', guardNextTurn);
  if (maxTools !== null) {{
    const recordTools = () => writeFileSync({json.dumps(str(tool_budget_file))},
      JSON.stringify({{max_tool_calls: maxTools, admitted, denied}}));
    recordTools();
    pi.on('tool_call', () => {{
      if (admitted >= maxTools || turns >= maxTurns - 1) {{
        denied += 1;
        recordTools();
        return {{block: true, reason: 'Pi tool budget exhausted. Submit the final answer.'}};
      }}
      admitted += 1;
      recordTools();
    }});
  }}
  if ({json.dumps(remind)}) {{
    pi.on('context', (event) => {{
      const remaining = Math.max(0, maxTurns - turns);
      const remainingTime = deadlineMs === null ? 'unlimited (no task-time limit)' :
        Math.max(0, Math.floor((deadlineMs - Date.now()) / 1000)) + ' seconds at request start';
      const content = '[Diana runtime budget] Remaining assistant turns: ' + remaining +
        ' (including this response). Remaining task time: ' + remainingTime +
        '. A turn includes the response and its tools. ' +
        (maxTools === null ? '' : 'Remaining tool calls: ' + (maxTools - admitted) + '. ') +
        'Complete necessary tool work before the last turn. ' +
        (remaining <= 1 ? 'This is your last turn: do not call tools. ' : '') +
        'Deliver the final answer in the format required by the task, not plans ' +
        'for future work. Files alone are not a final answer unless the task ' +
        'explicitly requires file delivery. The hard turn limit and configured ' +
        'time policy remain unchanged.';
      return {{messages: [...event.messages, {{role: 'user', content, timestamp: Date.now()}}]}};
    }});
  }}
  pi.on('turn_end', (event, ctx) => {{
    // An aborted continuation can emit its own terminal event without a request.
    if (turns >= maxTurns) return;
    turns += 1;
    if (maxTools !== null && (admitted >= maxTools || turns >= maxTurns - 1)) {{
      pi.setActiveTools([]);
    }}
    const message = event.message;
    lastStopReason = message?.stopReason;
    const content = message?.content ?? [];
    const hasText = content.some(block => block.type === 'text' && block.text?.trim());
    const hasTools = content.some(block => block.type === 'toolCall');
    if (message?.role === 'assistant' && message.stopReason === 'stop' &&
        !hasText && !hasTools && turns < maxTurns &&
        deliveryRetries < {final_response_retries}) {{
      deliveryRetries += 1;
      writeFileSync({json.dumps(str(delivery_file))}, JSON.stringify({{retries: deliveryRetries}}));
      // Pi omits reasoning-only assistant messages from OpenAI requests. Carry
      // these public working notes as context, never as a submitted answer.
      const notes = content.filter(block => block.type === 'thinking')
        .map(block => block.thinking ?? '').join(' ');
      pi.sendUserMessage('Your previous turn ended without a final visible answer. ' +
        'Deliver the final answer in the format required by the task now, ' +
        'not more analysis or plans. ' +
        'Reasoning text and files alone are not final delivery. ' +
        'Continue from these previous public working notes rather than restarting: ' +
        JSON.stringify(notes), {{deliverAs: 'followUp'}});
    }}
    // Pi has persisted the assistant and tool results. Stop here before overflow
    // recovery can omit the length response, compact, and start another run.
    if (lastStopReason !== 'stop') guardNextTurn(event, ctx);
  }});
}}
"""
        )
        command += ["--extension", str(extension)]
    call_file = home / f"model-calls-{run_id}.json"
    call_extension = None
    if max_model_calls is not None:
        call_extension = home / f"model-calls-{run_id}.mjs"
        call_extension.write_text(
            f"""import {{ writeFileSync }} from 'node:fs';
export default function(pi) {{
  let calls = 0;
  pi.on('before_provider_request', (_event, ctx) => {{
    const exhausted = calls >= {max_model_calls};
    if (!exhausted) calls += 1;
    writeFileSync({json.dumps(str(call_file))}, JSON.stringify({{
      max_model_calls: {max_model_calls}, started_calls: calls, exhausted
    }}));
    if (exhausted) ctx.abort();
  }});
}}
"""
        )
        command += ["--extension", str(call_extension)]
    # stdin prevents a task string from becoming a CLI option or @file argument.
    PHASE = "execution"
    budget = None
    tool_budget = None
    delivery = None
    call_budget = None
    try:
        if progress_logging:
            if __package__:
                from .pi_progress import run_pi_with_progress
            else:
                from pi_progress import run_pi_with_progress
            process = run_pi_with_progress(
                command,
                input=request["problem"],
                env=environment,
                cwd=request.get("work_dir"),
                timeout=timeout,
                events_path=request.get("events_path"),
            )
        elif request.get("events_path"):
            # Pi writes each JSONL event straight into the host-visible trace, so
            # an episode stopped from outside still leaves its trajectory.
            with open(request["events_path"], "w", encoding="utf-8") as events:
                process = subprocess.run(
                    command,
                    input=request["problem"],
                    env=environment,
                    text=True,
                    encoding="utf-8",
                    stdout=events,
                    stderr=subprocess.PIPE,
                    cwd=request.get("work_dir"),
                    check=True,
                    timeout=timeout,
                )
            process.stdout = Path(request["events_path"]).read_text(encoding="utf-8")
        else:
            process = subprocess.run(
                command,
                input=request["problem"],
                env=environment,
                text=True,
                encoding="utf-8",
                capture_output=True,
                cwd=request.get("work_dir"),
                check=True,
                timeout=timeout,
            )
        if budget_file.exists():
            budget = json.loads(budget_file.read_text(encoding="utf-8"))
        if tool_budget_file.exists():
            tool_budget = json.loads(tool_budget_file.read_text(encoding="utf-8"))
        if "max_tool_calls" in config and (
            not isinstance(tool_budget, dict)
            or tool_budget.get("max_tool_calls") != config["max_tool_calls"]
            or type(tool_budget.get("admitted")) is not int
            or not 0 <= tool_budget["admitted"] <= config["max_tool_calls"]
            or type(tool_budget.get("denied")) is not int
            or tool_budget["denied"] < 0
        ):
            raise RuntimeError(
                "Pi tool budget extension did not provide valid usage evidence"
            )
        if delivery_file.exists():
            delivery = json.loads(delivery_file.read_text(encoding="utf-8"))
        if max_model_calls is not None:
            if call_file.exists():
                call_budget = json.loads(call_file.read_text(encoding="utf-8"))
            validate_pi_model_call_receipt(call_budget, max_model_calls)
            if call_budget["exhausted"]:
                budget = budget or {"termination_reason": "max_model_calls"}
    finally:
        if call_extension is not None:
            call_extension.unlink(missing_ok=True)
            call_file.unlink(missing_ok=True)
        if extension is not None:
            extension.unlink(missing_ok=True)
        budget_file.unlink(missing_ok=True)
        tool_budget_file.unlink(missing_ok=True)
        delivery_file.unlink(missing_ok=True)
        if runtime_extension is not None:
            runtime_extension.unlink(missing_ok=True)
    if "DIANA_RUNTIME_FAILURE context_exhausted\n" in process.stderr:
        exhaustion = _context_exhaustion(process.stderr, runtime_settings)
        if exhaustion is not None:
            PHASE = "context_exhausted"
            raise PiContextExhausted(exhaustion, model["input"], settings.get("retry"))
    if (
        "DIANA_RUNTIME_FAILURE tokenize\n" in process.stderr
        or "DIANA_RUNTIME_FAILURE context_exhausted\n" in process.stderr
    ):
        PHASE = "tokenize"
        raise RuntimeError(
            "Pi tokenizer preparation failed; no partial answer accepted"
        )
    if "DIANA_RUNTIME_FAILURE " in process.stderr:
        PHASE = "execution"
        raise RuntimeError(
            "Pi runtime request policy failed; no partial answer accepted"
        )
    if any(
        marker in process.stderr.lower()
        for marker in (
            "failed to load extension",
            "extension issues",
            "extension errors",
            "extension error (",
            "error loading extension",
        )
    ):
        PHASE = "plugin"
        raise ValueError("Pi extension failed to load")
    PHASE = "protocol"
    # JSONL uses LF; splitlines() also splits legal Unicode inside JSON strings.
    events = [json.loads(line) for line in process.stdout.split("\n") if line.strip()]
    messages = [
        event["message"] for event in events if event.get("type") == "message_end"
    ]
    assistants = [m for m in messages if m.get("role") == "assistant"]
    if not assistants:
        raise ValueError("Pi returned no assistant message")
    # The SDK retains abandoned responses for retry diagnostics. Never present
    # their partial text or unexecuted tool calls as committed conversation.
    failed_stops = {"error", "aborted"}
    completed_assistants = [
        message
        for message in assistants
        if message.get("stopReason") not in failed_stops
    ]
    final = (
        completed_assistants[-1] if budget and completed_assistants else assistants[-1]
    )
    if final.get("stopReason") in failed_stops:
        PHASE = "execution"
        raise RuntimeError("Pi model request did not complete")
    usage = _pi_usage(assistants)
    return {
        "answer": text_blocks(final.get("content", [])),
        "trajectory": pi_messages(
            [
                message
                for message in messages
                if not (
                    message.get("role") == "assistant"
                    and message.get("stopReason") in failed_stops
                )
            ]
        ),
        "response_json": {
            "native_events": events,
            "model_input": model["input"],
            "retry_policy": settings.get("retry"),
            "transient_retries": [
                event
                for event in events
                if event.get("type") in {"auto_retry_start", "auto_retry_end"}
            ],
            **(
                {
                    "runtime_budgets": [
                        json.loads(line.removeprefix("DIANA_RUNTIME_BUDGET "))
                        for line in process.stderr.splitlines()
                        if line.startswith("DIANA_RUNTIME_BUDGET ")
                    ]
                }
                if runtime_settings
                else {}
            ),
            **({"turn_budget": budget} if budget else {}),
            **({"tool_budget": tool_budget} if tool_budget else {}),
            **({"mcp_candidate_composition": True} if candidate_mcp else {}),
            **({"final_response_delivery": delivery} if delivery else {}),
            **({"model_call_budget": call_budget} if call_budget is not None else {}),
        },
        "reasoning_trajectory": [
            {
                "role": "assistant",
                "type": "reasoning",
                "content": text_blocks(m.get("content", []), "thinking"),
            }
            for m in completed_assistants
            if text_blocks(m.get("content", []), "thinking")
        ],
        "token_usage": usage,
        "finish_reason": "length"
        if budget and not budget.get("preserved_final_stop")
        else final.get("stopReason"),
    }


def _pi_usage(assistants):
    usage = {}
    for message in assistants:
        values = message.get("usage", {})
        if "input" in values or "output" in values:
            usage["prompt_tokens"] = (
                usage.get("prompt_tokens", 0)
                + values.get("input", 0)
                + values.get("cacheRead", 0)
                + values.get("cacheWrite", 0)
            )
            usage["completion_tokens"] = usage.get("completion_tokens", 0) + values.get(
                "output", 0
            )
    return usage


def pi_trace_projection(path):
    """The committed trajectory and token usage in a Pi JSONL events trace.

    Read on the host after a run that never returned, for example one stopped
    when its episode ended. A last line cut by that stop is skipped.
    """
    messages = []
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"message_end"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if (
                isinstance(event, dict)
                and event.get("type") == "message_end"
                and isinstance(event.get("message"), dict)
            ):
                messages.append(event["message"])
    failed_stops = {"error", "aborted"}
    assistants = [m for m in messages if m.get("role") == "assistant"]
    completed = [m for m in assistants if m.get("stopReason") not in failed_stops]
    abandoned = {id(m) for m in assistants} - {id(m) for m in completed}
    return {
        "trajectory": pi_messages([m for m in messages if id(m) not in abandoned]),
        "reasoning_trajectory": [
            {
                "role": "assistant",
                "type": "reasoning",
                "content": text_blocks(m.get("content", []), "thinking"),
            }
            for m in completed
            if text_blocks(m.get("content", []), "thinking")
        ],
        "token_usage": _pi_usage(assistants),
        "messages": len(messages),
    }


def pi_messages(messages):
    """Map Pi blocks and toolResult linkage to the persisted Diana schema."""
    trajectory = []
    for message in messages:
        if message.get("role") == "toolResult":
            trajectory.append(
                {
                    "role": "tool_result",
                    "type": "tool_result",
                    "tool_use_id": message["toolCallId"],
                    "content": text_blocks(message.get("content", [])),
                    "is_error": message.get("isError", False),
                }
            )
            continue
        step = {
            "role": message["role"],
            "content": text_blocks(message.get("content", [])),
        }
        thinking = text_blocks(message.get("content", []), "thinking")
        if thinking:
            step["thinking"] = thinking
        calls = [
            block
            for block in message.get("content", [])
            if isinstance(block, dict) and block.get("type") == "toolCall"
        ]
        if calls:
            step["tool_calls"] = [
                {"id": call["id"], "tool": call["name"], "input": call["arguments"]}
                for call in calls
            ]
        trajectory.append(step)
    return trajectory


def deepseek_events(events):
    """Project completed messages/tools; chunks duplicate message-level usage."""
    trajectory = []
    usage = {}
    for event in events:
        kind, data = event.get("type"), event.get("data", {})
        if kind == "assistant/message":
            message = data["message"]
            content = text_blocks(message.get("content", []))
            thinking = "\n".join(
                block["text"]
                for block in message.get("content", [])
                if block.get("type") == "reasoning"
            )
            if content or thinking:
                step = {"role": "assistant", "content": content}
                if thinking:
                    step["thinking"] = thinking
                trajectory.append(step)
            # The pinned runtime publishes the aggregate for each completed
            # model request here, as well as duplicate streaming usage chunks.
            values = data.get("usage") or {}
            # The pinned SDK reports uncached input separately from cache hits
            # and writes. All three consume prompt tokens; streaming chunks
            # repeat this message-level evidence and must not be counted again.
            if "inputTokens" in values:
                prompt_tokens = (
                    values["inputTokens"]
                    + values.get("cacheReadTokens", 0)
                    + values.get("cacheWriteTokens", 0)
                )
                usage["prompt_tokens"] = usage.get("prompt_tokens", 0) + prompt_tokens
            for source, target in (
                ("outputTokens", "completion_tokens"),
                ("totalTokens", "total_tokens"),
                ("cacheReadTokens", "cache_read_tokens"),
                ("cacheWriteTokens", "cache_write_tokens"),
            ):
                if source in values:
                    usage[target] = usage.get(target, 0) + values[source]
        elif kind == "user/message":
            trajectory.append(
                {"role": "user", "content": text_blocks(data.get("content", []))}
            )
        elif kind == "tool/call":
            arguments = data.get("arguments", {})
            if isinstance(arguments, str):
                # Preserve unparsable tool input for diagnosis, not a fake call.
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = {"raw_arguments": arguments}
            trajectory.append(
                {
                    "role": "assistant",
                    "type": "tool_use",
                    "id": data["callId"],
                    "tool": data["name"],
                    "input": arguments,
                }
            )
        elif kind == "tool/result":
            for block in data["message"].get("content", []):
                if block.get("type") == "tool-result":
                    trajectory.append(
                        {
                            "role": "tool_result",
                            "type": "tool_result",
                            "tool_use_id": block["toolCallId"],
                            "content": text_blocks(block.get("content", [])),
                            "is_error": block.get("isError", False),
                        }
                    )
    return trajectory, usage


def deepseek_patches(config, *, tools_guard_path=None):
    """Compose official SDK plugins; never silently replace persistent shell semantics."""
    patches = []
    provider = {}
    if "request_retries" in config:
        provider["retryPolicy"] = {
            "mode": "normal",
            "maxRetries": config["request_retries"],
        }
    if "stream_idle_timeout" in config:
        provider["streamIdleTimeoutMs"] = config["stream_idle_timeout"] * 1000
    if config.get("model_api") == "openai-completions":
        model = {"id": config["model"], "name": config["model"]}
        if "context_window" in config:
            model["contextWindow"] = config["context_window"]
        if config["model"] == "gpt-6-luna" and config.get("reasoning") == "medium":
            # The SDK's custom route has no installed catalog entry for Luna.
            model["reasoningEfforts"] = {"medium": "medium"}
        route = {
            **provider,
            "api": "openai-completions",
            "apiKeyEnv": "DEEPSEEK_API_KEY",
            "baseURL": config["api_base"],
            "models": [model],
        }
        patches.append(
            {
                "insert": [
                    {
                        "id": "diana-gateway",
                        "name": "@deepseek-ai/dsh-llm-pi-ai",
                        "config": {"providers": {"diana-gateway": route}},
                    }
                ]
            }
        )
    elif provider:
        patches.append({"id": "llm-deepseek", "config": provider})
    if config.get("disable_tools", False):
        if tools_guard_path is None:
            raise ValueError(
                "Disabled DeepSeek tools require the trusted registry guard"
            )
        patches.extend(
            {"id": name, "disabled": True}
            for name in (
                "persistent-bash",
                "terminal-bash",
                "persistent-pwsh",
                "terminal-pwsh",
                "str-replace-editor",
            )
        )
        patches.append(
            {"insert": [{"id": "diana-disabled-tools", "name": str(tools_guard_path)}]}
        )
    elif config.get("shell_mode", "persistent") == "subprocess":
        timeout_ms = config.get("bash_timeout", config.get("timeout", 120)) * 1000
        patches.extend(
            [
                {"id": "persistent-bash", "disabled": True},
                {"id": "terminal-bash", "disabled": True},
                {
                    "insert": [
                        {
                            "id": "diana-subprocess-bash",
                            "name": "@deepseek-ai/dsh-bash-local",
                            "config": {
                                "timeoutMs": timeout_ms,
                                "maxTimeoutMs": timeout_ms,
                            },
                        },
                        {"id": "diana-shell-env", "name": "@deepseek-ai/dsh-shell-env"},
                        {
                            "id": "diana-bash-tool",
                            "name": "@deepseek-ai/dsh-tool-bash",
                            "config": {"enableRunInBackground": False},
                        },
                    ]
                },
            ]
        )
    elif "bash_timeout" in config:
        patches.append(
            {
                "id": "persistent-bash",
                "config": {"timeoutMs": 1000 * config["bash_timeout"]},
            }
        )
    if "candidate_entry" in config:
        patches.append(
            {
                "insert": [
                    {
                        "id": "diana-candidate",
                        "name": config.get(
                            "candidate_path", "/candidate/" + config["candidate_entry"]
                        ),
                    }
                ]
            }
        )
    return patches


def deepseek_thinking_patch(config):
    """Own exactly one typed field through the SDK's public extension registry."""
    plugin = Path(os.environ["HOME"]) / "diana-thinking-v1.ts"
    plugin.write_text(
        "export const name = 'diana-thinking-v1';\n"
        "export const inject = ['deepseekLlmApiExtensions'];\n"
        "export function apply(ctx) {\n"
        "  ctx.deepseekLlmApiExtensions.register('chat_template_kwargs', {\n"
        "    prepare() { return { value: { enable_thinking: "
        + json.dumps(config["enable_thinking"])
        + " } }; }\n"
        "  });\n"
        "}\n"
    )
    return {"insert": [{"id": "diana-thinking-v1", "name": str(plugin)}]}


def deepseek_run(request):
    global PHASE
    from deepseek_harness import DeepSeekHarness

    config = request["config"]
    options = {
        "provider": "diana-gateway"
        if config.get("model_api") == "openai-completions"
        else "deepseek-official",
        "model": config["model"],
        "cwd": request.get("work_dir", "/work"),
        "runtime_cwd": request.get("work_dir", "/work"),
        "dsh_home": str(Path(os.environ["HOME"]) / "dsh-home")
        if config.get("runtime") == "process"
        else "/tmp/dsh-home",
        "profile": "sdk-minimal",
        "base_url": config["api_base"],
        "api_key": config.get("api_key", "keyless"),
        "request_timeout_seconds": config.get("timeout", 120),
        "env": {
            "DSH_SYSTEM_PROMPT": config.get(
                "system_prompt", "Solve the task using available tools."
            )
        },
    }
    for field, target in (
        ("reasoning", "reasoning_effort"),
        ("max_tokens", "max_tokens"),
    ):
        if field in config:
            options[target] = config[field]
    if config.get("enable_thinking") is False and "reasoning" not in config:
        options["reasoning_effort"] = "off"
    if config.get("training", {}).get("enabled", True) and "training" in config:
        # The checkpoint contract freezes enable_thinking=False. The SDK's
        # default is high reasoning, which would otherwise change that policy.
        options["reasoning_effort"] = "off"
    tools_guard_path = None
    if config.get("disable_tools", False):
        # A provider-owned plugin uses the official monotonic guard. It also
        # rejects a forced call to any future/scoped tool, independently of
        # the known sdk-minimal tool plugins disabled below. No SDK patching.
        tools_guard_path = Path(os.environ["HOME"]) / "diana-disabled-tools.mjs"
        tools_guard_path.write_text(
            'export const inject = ["tools"];\n'
            "export function apply(ctx) {\n"
            '  ctx.tools.guard(() => "Diana disable_tools forbids tool execution");\n'
            "}\n"
        )
    patches = deepseek_patches(config, tools_guard_path=tools_guard_path)
    tool_budget_file = None
    if "max_tool_calls" in config:
        tool_budget_file = Path(os.environ["HOME"]) / "diana-tool-budget.json"
        guard = Path(os.environ["HOME"]) / "diana-tool-budget.mjs"
        guard.write_text(
            'import {writeFileSync} from "node:fs";\n'
            'export const inject = ["tools"];\n'
            "export function apply(ctx) {\n"
            f"  const max = {config['max_tool_calls']};\n"
            f"  const file = {json.dumps(str(tool_budget_file))};\n"
            "  let admitted = 0, denied = 0;\n"
            "  const save = () => writeFileSync(file, JSON.stringify({max_tool_calls:max,admitted,denied}));\n"
            "  save();\n"
            "  ctx.tools.guard(() => {\n"
            '    if (admitted >= max) { denied++; save(); return "Tool call limit reached"; }\n'
            "    admitted++; save();\n"
            "  });\n"
            "}\n"
        )
        patches.append({"insert": [{"id": "diana-tool-budget", "name": str(guard)}]})
    if "enable_thinking" in config:
        patches.append(deepseek_thinking_patch(config))
    if patches:
        # JSON is valid YAML. The runtime compiles the local TS plugin; no package
        # installation or candidate-controlled startup command is involved.
        patch = (
            Path(os.environ["HOME"]) / "candidate.patch.yml"
            if config.get("runtime") == "process"
            else Path("/tmp/candidate.patch.yml")
        )
        patch.write_text(json.dumps(patches))
        options["patches"] = (str(patch),)
    PHASE = "initialization"
    with DeepSeekHarness(**options) as harness:
        PHASE = "execution"
        captured_events = []
        turn_budget = None
        started_steps = 0

        def on_notification(notification):
            nonlocal started_steps, turn_budget
            if notification.method != "session.event":
                return
            if notification.payload.get("sessionId") != "task":
                return
            event = notification.payload.get("event")
            if not isinstance(event, dict):
                return
            captured_events.append(event)
            if event.get("type") != "step/start" or "max_turns" not in config:
                return
            started_steps += 1
            if started_steps <= config["max_turns"]:
                return
            completed = sum(item.get("type") == "step/end" for item in captured_events)
            turn_budget = {
                "max_turns": config["max_turns"],
                "completed_turns": completed,
                "termination_reason": "max_turns",
            }
            # The pinned SDK has no public session-cancel method. The extra
            # step/start is the first observable sign that the agent would
            # exceed the budget, so stop only this bridge-owned runtime while
            # retaining all events already delivered to this callback.
            process = getattr(harness.client, "_proc", None)
            if process is not None and process.poll() is None:
                process.terminate()

        try:
            result = harness.run(
                request["problem"], session_id="task", on_notification=on_notification
            )
        except Exception:
            if turn_budget is None:
                raise
            result = SimpleNamespace(
                events=captured_events,
                final_response="",
                finish_reason="length",
            )
    trajectory, usage = deepseek_events(result.events)
    tool_budget = None
    if tool_budget_file is not None:
        tool_budget = json.loads(tool_budget_file.read_text())
        if (
            tool_budget.get("max_tool_calls") != config["max_tool_calls"]
            or type(tool_budget.get("admitted")) is not int
            or not 0 <= tool_budget["admitted"] <= config["max_tool_calls"]
            or type(tool_budget.get("denied")) is not int
            or tool_budget["denied"] < 0
        ):
            raise ValueError("Invalid DeepSeek tool budget receipt")
    return {
        "answer": result.final_response,
        "finish_reason": "length"
        if turn_budget or result.finish_reason == "max-tokens"
        else result.finish_reason,
        "trajectory": trajectory,
        "reasoning_trajectory": [
            {"role": "assistant", "type": "reasoning", "content": step["thinking"]}
            for step in trajectory
            if step.get("thinking")
        ],
        "token_usage": usage,
        "response_json": {
            "native_events": result.events,
            "native_finish_reason": result.finish_reason,
            **({"tool_budget": tool_budget} if tool_budget is not None else {}),
            **({"turn_budget": turn_budget} if turn_budget else {}),
        },
    }


# Credentials of this request, redacted from any diagnostic text it prints.
_SECRETS: list[str] = []


def _diagnostic_message(exc: BaseException, limit: int = 500) -> str:
    text = str(exc)
    for secret in _SECRETS:
        text = text.replace(secret, "<redacted>")
    text = re.sub(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{8,}", "<redacted>", text)
    return text[:limit]


def main():
    request = json.load(sys.stdin)
    config = request.get("config") or {}
    _SECRETS.extend(
        value
        for value in (
            config.get("api_key"),
            (request.get("tool_session") or {}).get("key"),
            os.environ.get("DIANA_MODEL_API_KEY"),
        )
        if isinstance(value, str) and value
    )
    Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)
    attachments = Path(request.get("input_dir", "/input")) / "attachments"
    if attachments.exists():
        shutil.copytree(
            attachments, Path(request.get("work_dir", "/work")) / "attachments"
        )
    result = pi_run(request) if request["harness"] == "pi" else deepseek_run(request)
    if "output_files" in request["config"]:
        files, missing = collect_output_files(
            request.get("work_dir", "/work"), request["config"]["output_files"]
        )
        result.update(workspace_file_contents=files, missing_output_files=missing)
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        diagnostic = {
            "error": type(exc).__name__,
            "stage": PHASE,
            # Truncated, with this request's credentials redacted.
            "message": _diagnostic_message(exc),
        }
        if isinstance(exc, PiThinkingBudgetRuntimeError):
            diagnostic["pi_version"] = exc.version
        if isinstance(exc, PiContextExhausted):
            diagnostic.update(
                context_exhaustion=exc.context_exhaustion,
                model_input=exc.model_input,
                retry_policy=exc.retry_policy,
            )
        print(json.dumps(diagnostic), file=sys.stderr)
        sys.exit(1)
