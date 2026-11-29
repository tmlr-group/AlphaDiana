"""Describe and check the solver boundary an Apollo recipe actually configures.

The description is derived from the loaded recipe, not from caller claims, and
is attached to every Apollo response so scorers can re-check what ran.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

# AlphaApollo's public workspace tools; with workspace_tool_image they execute in
# rootless Podman with only the task directory mounted (no host paths, network or GPU).
WORKSPACE_TOOL_IDS = frozenset({"read", "bash", "edit", "write", "grep", "find", "ls"})
PINNED_IMAGE = re.compile(
    r"(?:sha256:|[A-Za-z0-9][A-Za-z0-9._:/-]*@sha256:)[0-9a-f]{64}"
)
WORKSPACE_ONLY = "apollo_pi_podman_workspace_only"
# Fail closed: any other key could grant a host executable, environment, launcher
# or server (for example session.cli, session.env or session.mcp_servers).
RUNTIME_OPTION_KEYS = frozenset(
    {
        "agent",
        "model",
        "candidate_file",
        "concurrency",
        "reuse_workspace",
        "reuse_session",
        "keep_workspaces",
        "workspace_root",
        "workspace_tool_image",
        "tools",
        "session",
        "max_observation_stream_bytes",
        "tool_result_feedback",
    }
)
SESSION_KEYS = frozenset(
    {
        "provider",
        "thinking",
        "timeout_s",
        "isolate_discovery",
        "tool_mode",
        "context_limit",
        "tokenize_timeout_s",
        "max_turns",
        "extra_args",
        "audit_directory",
        "sampling",
        "compaction",
    }
)
# Pi loads these from its agent directory even without context-file discovery.
PI_SYSTEM_FILES = ("SYSTEM.md", "APPEND_SYSTEM.md")
# Hashed and held constant for a run. auth.json is checked separately below
# because Pi itself creates it ("{}") on first start.
PI_CONFIG_FILES = (
    "models.json",
    "settings.json",
    "mcp.json",
    "trust.json",
    "oauth.json",
)
# mcp.json: stdio servers Pi would start without --no-extensions. The label
# relies on Apollo passing --no-extensions under isolate_discovery for agent-dir
# extensions; rejecting mcp.json removes this one regardless.
# oauth.json: Pi migrates it into auth.json at startup, after this check ran.
PI_FORBIDDEN_FILES = ("mcp.json", "oauth.json")
API_KEY_ENTRY_KEYS = frozenset({"type", "key", "env"})
# Excluded from drift: presence changes when Pi first creates the file. Its
# content is held constant through auth_json_sha256 instead. Of Pi 1.5.0's
# startup migrations only migrateAuthToAuthJson moves content into auth.json
# (from oauth.json and settings.json apiKeys, both rejected); none write
# models.json.
VOLATILE_HOST_KEYS = ("auth_json_present",)
_MISSING = object()
_RUN_SALT = os.urandom(16).hex()
PI_PACKAGE = "@earendil-works/pi-coding-agent"
# Pi releases qualified for the FlashInfer agent protocol (docs/domains/software).
PI_VERSIONS = frozenset({"1.5.0"})


def _workspace_tools_supported() -> bool:
    try:
        return (
            importlib.util.find_spec(
                "alphaapollo.reasoning.agents.external.bridge.workspace_tools"
            )
            is not None
        )
    except (ImportError, ValueError):
        return False


def _sha256(path) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _tree_sha256(paths, root) -> str:
    """Digest of relative paths and file contents (order-independent of discovery)."""
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: item.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update((_sha256(path) or "unreadable").encode("ascii") + b"\n")
    return digest.hexdigest()


def _pi_package(resolved: str | None) -> dict:
    """The npm package that owns the resolved `pi`, its declared bin and its digest."""
    missing = dict.fromkeys(
        (
            "package",
            "package_version",
            "bin_entry",
            "bin_path",
            "bundle",
            "package_sha256",
        )
    )
    if resolved is None:
        return missing
    for parent in Path(resolved).parents:
        manifest = parent / "package.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("name") != PI_PACKAGE:
            continue
        bins = data.get("bin")
        entry = bins.get("pi") if isinstance(bins, dict) else bins
        bundle = parent / "dist" / "bundle"
        files = [manifest] + [p for p in bundle.rglob("*") if p.is_file()]
        return {
            "package": str(parent),
            "package_version": data.get("version"),
            "bin_entry": entry,
            "bin_path": os.path.realpath(parent / entry)
            if isinstance(entry, str)
            else None,
            "bundle": str(bundle),
            "package_sha256": _tree_sha256(files, parent),
        }
    return missing


def _run_version(executable: str | None) -> str | None:
    if executable is None:
        return None
    try:
        completed = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None
    version = completed.stdout.strip()
    return version if completed.returncode == 0 and version else None


def _agent_dir(raw: str | None) -> tuple[Path, str | None]:
    """Resolve PI_CODING_AGENT_DIR; refuse forms Pi would resolve differently."""
    if raw is None:
        return Path(os.path.expanduser("~/.pi/agent")), None
    if raw != raw.strip() or raw.strip().lower().startswith("file:"):
        return Path(raw), "PI_CODING_AGENT_DIR must be a plain absolute path"
    # Pi's normalizePath expands only `~` and `~/`; `~user` stays relative and
    # would resolve inside the task workspace.
    home = os.path.expanduser("~")
    if raw == "~":
        path = home
    elif raw.startswith("~/"):
        path = home + raw[1:]
    elif raw.startswith("~"):
        return Path(raw), "PI_CODING_AGENT_DIR must not use ~user"
    else:
        path = raw
    if not os.path.isabs(path):
        # Pi would resolve it against the task workspace.
        return Path(path), "PI_CODING_AGENT_DIR must be absolute"
    if not os.path.isdir(path):
        return Path(path), "PI_CODING_AGENT_DIR must be an existing directory"
    return Path(path), None


def _pi_host() -> dict:
    """The Pi installation, environment and agent directory a session resolves."""
    # Apollo starts a bare `pi` with cwd = task workspace: an empty or relative
    # PATH entry would resolve there. Resolve from absolute entries only and
    # record whether any other entry exists (an error for the label).
    entries = os.environ.get("PATH", "").split(os.pathsep)
    absolute = os.pathsep.join(entry for entry in entries if os.path.isabs(entry))
    executable = shutil.which("pi", path=absolute)
    resolved = os.path.realpath(executable) if executable else None
    agent_dir, agent_dir_error = _agent_dir(os.environ.get("PI_CODING_AGENT_DIR"))
    node = shutil.which("node", path=absolute)
    return {
        "executable": resolved,
        "version": _run_version(executable),
        **_pi_package(resolved),
        # Recorded, not verified: node and its flags are trusted host inputs.
        "node": os.path.realpath(node) if node else None,
        "node_version": _run_version(node),
        "path_relative_entries": sum(not os.path.isabs(entry) for entry in entries),
        # Presence only: the value may carry flags or secrets.
        "node_options_set": bool(os.environ.get("NODE_OPTIONS")),
        "pi_env": sorted(
            name
            for name in os.environ
            if name.startswith("PI_") and name != "PI_CODING_AGENT_DIR"
        ),
        "agent_dir": str(agent_dir),
        "agent_dir_error": agent_dir_error,
        "agent_system_files": sorted(
            name for name in PI_SYSTEM_FILES if (agent_dir / name).exists()
        ),
        "agent_config_sha256": {
            name: _sha256(agent_dir / name)
            for name in PI_CONFIG_FILES
            if (agent_dir / name).is_file()
        },
        "auth_json_present": (agent_dir / "auth.json").is_file(),
        **_auth_projection(agent_dir / "auth.json"),
        "settings_json_error": _settings_error(agent_dir / "settings.json"),
    }


def _canonical_sha256(value) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _is_command(value) -> bool:
    """Pi runs `!`-prefixed config values as host shell commands."""
    return isinstance(value, str) and value.lstrip().startswith("!")


def _read_json(path: Path, name: str):
    """Parsed JSON or an error; a missing file is _MISSING."""
    if not path.exists() and not path.is_symlink():
        return _MISSING, None
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None, f"{name} is not readable JSON"


def _salted_sha256(value) -> str:
    # Digests are compared only within one run; a per-process salt keeps them
    # from being matched against guessed secrets.
    return _canonical_sha256({"salt": _RUN_SALT, "value": value})


def _auth_projection(path: Path) -> dict:
    """A drift-stable, secret-free view of auth.json; anything Pi could execute
    or rewrite on its own is an error.

    A missing file equals the `{}` Pi creates on first start. Only `api_key`
    entries are admitted: Pi runs a `!`-prefixed `key` or `env` value as a host
    command, and an OAuth refresh replaces the whole entry with
    provider-specific, server-derived fields (endpoints, model lists, scopes),
    so no projection can be both refresh-tolerant and endpoint-safe without
    mirroring each provider's refresh code. Use a dedicated agent directory.
    """
    data, error = _read_json(path, "auth.json")
    if error is not None or data is _MISSING:
        data = {}
    elif not isinstance(data, dict):
        data, error = {}, "auth.json must be an object of provider entries"
    projection = {}
    for provider, entry in sorted(data.items()):
        kind = entry.get("type") if isinstance(entry, dict) else None
        if kind != "api_key":
            error = (
                f"auth.json entry {provider!r} must be an api_key entry "
                "(OAuth and other types are not allowed for the label)"
            )
            projection[provider] = {"type": "unsupported"}
            continue
        key, env = entry.get("key"), entry.get("env", {})
        values = [key] if key is not None else []
        if (
            set(entry) - API_KEY_ENTRY_KEYS
            or (key is not None and not isinstance(key, str))
            or not isinstance(env, dict)
            or not all(isinstance(v, str) for v in env.values())
            or (key is None and not env)
        ):
            error = f"auth.json entry {provider!r} is malformed"
            projection[provider] = {"type": "malformed"}
            continue
        if any(_is_command(v) for v in values + list(env.values())):
            error = f"auth.json entry {provider!r} runs a host command"
        projection[provider] = {
            "type": kind,
            "key_sha256": _salted_sha256(key) if isinstance(key, str) else None,
            "env_sha256": _salted_sha256(env),
        }
    return {
        "auth_json_error": error,
        "auth_json_providers": {
            name: item["type"] for name, item in projection.items()
        },
        "auth_json_sha256": _salted_sha256(projection),
    }


def _settings_error(path: Path) -> str | None:
    """Pi migrates settings.json `apiKeys` into a new auth.json on start."""
    data, error = _read_json(path, "settings.json")
    if error:
        return error
    if data is _MISSING:
        return None
    if isinstance(data, dict) and "apiKeys" in data:
        return "settings.json must not hold apiKeys (Pi migrates them into auth.json)"
    return None


def _skill_path_error(value: str) -> str | None:
    """Pi trims, expands ~ and file:, and resolves relative to the workspace."""
    if value != value.strip() or value.startswith(("~", "file:")):
        return "must be a plain path"
    if not os.path.isabs(value):
        return "must be absolute"
    if not os.path.exists(value):
        return "does not exist"
    return None


def _redacted_args(extra_args) -> list[str]:
    """Record flags and valid --skill paths; never an arbitrary value."""
    args = [str(arg) for arg in extra_args]
    recorded = []
    for index, value in enumerate(args):
        if index % 2 == 0:
            recorded.append(value)
            continue
        problem = (
            _skill_path_error(value)
            if args[index - 1] == "--skill"
            else "not a --skill path"
        )
        recorded.append(value if problem is None else f"<redacted: {problem}>")
    return recorded


def _skill_digests(extra_args) -> dict:
    """Content digests of every --skill directory or file Pi is given."""
    digests = {}
    for flag, value in zip(extra_args[::2], extra_args[1::2]):
        if flag != "--skill" or _skill_path_error(value):
            digests[value] = None
            continue
        path = Path(value)
        if path.is_dir():
            files = [
                p for p in path.rglob("*") if p.is_file() and ".git" not in p.parts
            ]
            digests[value] = _tree_sha256(files, path)
        else:
            digests[value] = _sha256(path)
    return digests


def _role_tools(workflow, runtime_name) -> list[str]:
    """Tools granted by the roles of agent steps that run on this runtime."""
    roles = {role.id: role for role in getattr(workflow, "roles", ()) or ()}
    tools = []
    for step in getattr(workflow, "steps", ()) or ():
        role = roles.get(step.role)
        if role is None or step.kind != "agent" or role.target != runtime_name:
            continue
        for tool in getattr(role, "tools", ()) or ():
            if tool not in tools:
                tools.append(str(tool))
    return tools


def _plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _plain(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def composed_sha256(recipe) -> str | None:
    """Digest of the fully composed recipe (includes referenced workflow files)."""
    if not dataclasses.is_dataclass(recipe):
        return None
    encoded = json.dumps(_plain(recipe), sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def describe(recipe) -> dict:
    """Return the tool surface and file boundary of each runtime and the workflow."""
    runtimes = {}
    workflow = getattr(recipe, "workflow", None)
    for name, resource in (getattr(recipe, "runtimes", None) or {}).items():
        options = dict(resource.options)
        session = dict(options.get("session") or {})
        runtime_tools = [str(tool) for tool in options.get("tools") or ()]
        role_tools = _role_tools(workflow, name)
        runtimes[name] = {
            "type": resource.type,
            "agent": options.get("agent"),
            "model": options.get("model"),
            "candidate_file": options.get("candidate_file"),
            "workspace_tool_image": options.get("workspace_tool_image"),
            # Apollo grants Pi the union of runtime and role tools.
            "tools": runtime_tools + [t for t in role_tools if t not in runtime_tools],
            "role_tools": role_tools,
            "option_keys": sorted(options),
            "session_keys": sorted(session),
            "tool_mode": session.get("tool_mode", "default"),
            "host_mcp_servers": sorted(session.get("mcp_servers") or {}),
            "isolate_discovery": session.get("isolate_discovery") is True,
            "extra_args": _redacted_args(session.get("extra_args") or ()),
            "skills": _skill_digests(_redacted_args(session.get("extra_args") or ())),
            "workspace_reuse": {
                key: options.get(key)
                for key in ("reuse_workspace", "reuse_session", "keep_workspaces")
            },
        }
    steps = list(getattr(workflow, "steps", ()) or ())
    return {
        "composed_sha256": composed_sha256(recipe),
        "pi_host": _pi_host(),
        # An Apollo build without this module would ignore workspace_tool_image.
        "workspace_tools_supported": _workspace_tools_supported(),
        "environment": getattr(getattr(recipe, "environment", None), "type", None),
        "verifiers": sorted(getattr(recipe, "verifiers", None) or {}),
        "runtimes": runtimes,
        "workflow_steps": [
            {"kind": step.kind, "output": bool(step.output)} for step in steps
        ],
        "workflow_transitions": len(getattr(workflow, "transitions", ()) or ()),
    }


def workspace_only_errors(boundary: dict, *, candidate_file: str) -> list[str]:
    """Errors unless one Pi solver can only reach its own task directory."""
    errors = []
    if boundary.get("workspace_tools_supported") is not True:
        errors.append("installed Apollo does not implement workspace_tool_image")
    if boundary.get("verifiers"):
        errors.append("solver recipe must be solver-only (no verifiers)")
    if boundary.get("environment") != "none":
        errors.append("solver recipe must use environment.type none")
    steps = boundary.get("workflow_steps") or []
    if (
        len(steps) != 1
        or steps[0] != {"kind": "agent", "output": True}
        or boundary.get("workflow_transitions")
    ):
        errors.append("solver workflow must be one agent step that is the output")
    runtimes = list((boundary.get("runtimes") or {}).values())
    if len(runtimes) != 1:
        return errors + ["solver recipe must have exactly one runtime"]
    runtime = runtimes[0]
    if runtime["type"] != "external" or runtime["agent"] != "pi":
        errors.append("solver runtime must be the external Pi agent")
    if runtime["candidate_file"] != candidate_file:
        errors.append(f"solver runtime must freeze candidate_file {candidate_file}")
    reuse = runtime.get("workspace_reuse")
    if not isinstance(reuse, dict) or any(reuse.values()):
        # A later Pi start must never read files an earlier agent wrote.
        errors.append(
            "reuse_workspace, reuse_session and keep_workspaces must be false or absent"
        )
    image = runtime["workspace_tool_image"]
    if not isinstance(image, str) or PINNED_IMAGE.fullmatch(image) is None:
        errors.append(
            "solver runtime must set a pinned workspace_tool_image (Podman task workspace)"
        )
    tools = runtime.get("tools") or []
    if not tools or not set(tools) <= WORKSPACE_TOOL_IDS:
        errors.append(
            "effective solver tools (runtime and role) must be a nonempty subset of "
            f"{sorted(WORKSPACE_TOOL_IDS)}: {tools}"
        )
    extra_options = sorted(set(runtime.get("option_keys") or ()) - RUNTIME_OPTION_KEYS)
    if runtime.get("option_keys") is None or extra_options:
        errors.append(
            f"solver runtime options not allowed: {extra_options or 'unrecorded'}"
        )
    extra_session = sorted(set(runtime.get("session_keys") or ()) - SESSION_KEYS)
    if runtime.get("session_keys") is None or extra_session:
        errors.append(
            f"Pi session options not allowed (e.g. cli, env): {extra_session or 'unrecorded'}"
        )
    if runtime["tool_mode"] != "no_builtin":
        errors.append("Pi tool_mode must be no_builtin (no host built-in tools)")
    if runtime["host_mcp_servers"]:
        errors.append("solver session must not declare host MCP servers")
    if not runtime["isolate_discovery"]:
        errors.append("Pi isolate_discovery must be true")
    host = boundary.get("pi_host") or {}
    if not host.get("executable") or not host.get("package_sha256"):
        errors.append(
            "the Pi package behind `pi` on PATH could not be resolved and hashed"
        )
    bundle = host.get("bundle") or ""
    if not host.get("bin_path") or host.get("executable") != host.get("bin_path"):
        errors.append("`pi` on PATH must be the package's declared bin entry")
    elif not host["bin_path"].startswith(os.path.join(bundle, "")):
        errors.append("the Pi bin entry must lie inside the hashed dist/bundle")
    if host.get("version") not in PI_VERSIONS:
        errors.append(
            f"Pi version {host.get('version')!r} is not one of {sorted(PI_VERSIONS)}"
        )
    elif host.get("version") != host.get("package_version"):
        errors.append("`pi --version` differs from the hashed package.json version")
    if host.get("node_options_set") is not False:
        errors.append("NODE_OPTIONS must be unset for the Pi solver")
    if host.get("path_relative_entries") != 0:
        errors.append(
            "PATH must contain only absolute entries (no empty or relative entry)"
        )
    if host.get("pi_env"):
        errors.append(f"Pi environment overrides are not allowed: {host['pi_env']}")
    if host.get("agent_dir_error"):
        errors.append(host["agent_dir_error"])
    auth_err = host.get("auth_json_error")
    auth_sha = host.get("auth_json_sha256")
    if (
        "auth_json_error" not in host
        or auth_err is not None
        or not isinstance(auth_sha, str)
        or not auth_sha
    ):
        errors.append(
            auth_err
            if isinstance(auth_err, str) and auth_err
            else "auth.json was not checked"
        )
    providers = host.get("auth_json_providers")
    if not isinstance(providers, dict) or any(
        kind != "api_key" for kind in providers.values()
    ):
        errors.append(
            "auth.json must hold only api_key entries "
            "(OAuth and other types are not allowed for the label)"
        )
    settings_err = host.get("settings_json_error")
    if "settings_json_error" not in host or settings_err is not None:
        errors.append(
            settings_err
            if isinstance(settings_err, str) and settings_err
            else "settings.json was not checked"
        )
    forbidden = sorted(
        set(host.get("agent_config_sha256") or {}) & set(PI_FORBIDDEN_FILES)
    )
    if forbidden:
        errors.append(f"Pi agent directory must not hold {forbidden}")
    if host.get("agent_system_files") != []:
        errors.append(
            "Pi agent directory must not hold SYSTEM.md/APPEND_SYSTEM.md: "
            f"{host.get('agent_system_files')}"
        )
    for value, digest in (runtime.get("skills") or {}).items():
        problem = _skill_path_error(value) or (
            None if digest else "could not be hashed"
        )
        if problem:
            errors.append(f"--skill {value!r} {problem}")
    extra = runtime["extra_args"]
    if (
        len(extra) % 2
        or any(flag != "--skill" for flag in extra[::2])
        or any(not value or value.startswith("-") for value in extra[1::2])
    ):
        errors.append("Pi extra_args may only add --skill PATH pairs")
    return errors


def claims_workspace_only(boundary: dict) -> bool:
    """Whether a recorded boundary qualifies for the workspace-only label."""
    runtimes = list((boundary.get("runtimes") or {}).values())
    candidate = runtimes[0].get("candidate_file") if len(runtimes) == 1 else None
    return isinstance(candidate, str) and not workspace_only_errors(
        boundary, candidate_file=candidate
    )


def _stable(boundary: dict) -> dict:
    host = {
        key: value
        for key, value in (boundary.get("pi_host") or {}).items()
        if key not in VOLATILE_HOST_KEYS
    }
    return {**boundary, "pi_host": host}


def boundary_drift(recorded: dict, recipe) -> list[str]:
    """Top-level boundary keys that differ from the recorded description."""
    current, recorded = _stable(describe(recipe)), _stable(recorded)
    return sorted(
        key
        for key in set(current) | set(recorded)
        if current.get(key) != recorded.get(key)
    )


def assert_unchanged(recorded: dict, recipe) -> None:
    """Fail if a workspace-only boundary drifted (Pi install, agent dir, skills, recipe)."""
    changed = boundary_drift(recorded, recipe)
    if changed:
        raise RuntimeError(f"Apollo solver boundary changed since setup: {changed}")
