"""Freeze explicitly selected prompt/skill inputs before campaign execution."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from alphacore.storage import read_bytes

from alphadiana.harness.base import is_runtime_skill_file, resolve_runtime_skill_folder

SNAPSHOT_KEY = "_campaign_skill_snapshot"
MAX_ASSET_BYTES = 64 * 1024 * 1024
MAX_ASSET_FILES = 4096


def _identity(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def freeze_agent_assets(config: dict) -> None:
    """Capture configured small input assets; never inspect models or datasets."""
    if SNAPSHOT_KEY in config:
        raise ValueError(f"{SNAPSHOT_KEY} is owned by campaign planning")
    prompt = config.get("agent_md_path")
    if prompt:
        path = Path(prompt).expanduser().resolve()
        if config.get("agent_md_content"):
            raise ValueError("Use agent_md_path or agent_md_content, not both")
        content = read_bytes(path.parent, path.name, limit=MAX_ASSET_BYTES)
        config["agent_md_content"] = content.decode("utf-8")
        config["agent_md_path"] = ""
        if not config.get("agent"):
            config["agent"] = path.stem
    if not config.get("skill_folder"):
        return
    root = Path(resolve_runtime_skill_folder(config["skill_folder"])).resolve()
    if not root.is_dir():
        raise ValueError("Campaign skill_folder must be an existing directory")
    files = {}
    total = 0
    for directory, folders, names in os.walk(root, followlinks=False):
        for name in folders + names:
            if (Path(directory) / name).is_symlink():
                raise ValueError(
                    "Campaign skills require regular files and directories"
                )
        for name in sorted(names):
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            content = read_bytes(root, relative, limit=MAX_ASSET_BYTES)
            if not is_runtime_skill_file(path, content=content):
                continue
            total += len(content)
            if total > MAX_ASSET_BYTES or len(files) >= MAX_ASSET_FILES:
                raise ValueError("Campaign input assets exceed 64 MiB or 4096 files")
            files[relative] = {
                "content": base64.b64encode(content).decode("ascii"),
                "execute": path.stat().st_mode & 0o111,
            }
    payload = {"name": root.name, "files": files}
    config[SNAPSHOT_KEY] = {**payload, "sha256": _identity(payload)}


def _validated_snapshot(config):
    value = config[SNAPSHOT_KEY]
    if not isinstance(value, dict) or set(value) != {"name", "files", "sha256"}:
        raise ValueError("Invalid campaign skill snapshot")
    name, files = value["name"], value["files"]
    if not isinstance(name, str) or name in {"", ".", ".."} or Path(name).name != name:
        raise ValueError("Invalid campaign skill folder name")
    if not isinstance(files, dict) or len(files) > MAX_ASSET_FILES:
        raise ValueError("Invalid campaign skill file inventory")
    if _identity({"name": name, "files": files}) != value["sha256"]:
        raise ValueError("Campaign skill content identity differs")
    total = 0
    decoded = {}
    for relative, item in files.items():
        path = Path(relative)
        if (
            not relative
            or path.is_absolute()
            or ".." in path.parts
            or str(path) != relative
        ):
            raise ValueError("Invalid campaign skill file path")
        if not isinstance(item, dict) or set(item) != {"content", "execute"}:
            raise ValueError("Invalid campaign skill file content")
        mode = item["execute"]
        if type(mode) is not int or mode & ~0o111:
            raise ValueError("Invalid campaign skill file permissions")
        data = base64.b64decode(item["content"], validate=True)
        total += len(data)
        if total > MAX_ASSET_BYTES:
            raise ValueError("Campaign input assets exceed 64 MiB")
        decoded[relative] = (data, mode)
    return value, decoded


def materialize_agent_assets(config) -> None:
    """Materialize a private frozen skill tree under the already-owned run lease."""
    if SNAPSHOT_KEY not in config.agent_config:
        return
    value, files = _validated_snapshot(config.agent_config)
    directory = Path(config.output_dir) / config.run_id / "campaign-inputs"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A fresh directory prevents changes to an old writable view from affecting
    # this execution. The input snapshot remains in the private saved plan.
    root = (
        Path(tempfile.mkdtemp(prefix=value["sha256"][:16] + "-", dir=directory))
        / value["name"]
    )
    config._campaign_input_directory = root.parent
    root.mkdir(mode=0o700)
    for relative, (data, mode) in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 | mode)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
    config.agent_config["skill_folder"] = str(root)


def cleanup_agent_assets(config) -> None:
    """Release this Runner's private materialization after its agent has drained."""
    directory = config.__dict__.pop("_campaign_input_directory", None)
    if directory is not None:
        shutil.rmtree(directory)
