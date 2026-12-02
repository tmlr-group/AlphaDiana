"""Candidate-local Pi harness bundles; the native host and ledger stay fixed."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath

SCHEMA = "diana.pi-harness-bundle.v1"
PI_PACKAGES = {"pi-coding-agent", "pi-agent-core", "pi-ai"}


def _member(root: Path, name: str) -> Path:
    if (
        not isinstance(name, str)
        or not name
        or "\\" in name
        or "\0" in name
        or PurePosixPath(name).is_absolute()
        or any(p in {"", ".", ".."} for p in name.split("/"))
    ):
        raise ValueError("Harness members require safe relative paths")
    path = root
    for part in name.split("/"):
        path = path / part
        if path.is_symlink():
            raise ValueError("Harness members cannot traverse symlinks")
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Harness member is unavailable: {name}")
    return path


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Harness manifest repeats a key")
        result[key] = value
    return result


def validate_bundle(root: Path, entry: str = "harness.json") -> dict:
    """Validate data only, without importing candidate code or starting Pi."""
    root = Path(root)
    value = json.loads(_member(root, entry).read_text(), object_pairs_hook=_unique)
    required = {"schema", "extension", "system_prompt", "system_prompt_mode"}
    if (
        not isinstance(value, dict)
        or not required <= value.keys()
        or value.keys() - (required | {"pi_overrides"})
    ):
        raise ValueError("Unexpected Pi harness manifest fields")
    if value["schema"] != SCHEMA or value["system_prompt_mode"] not in {
        "append",
        "replace",
    }:
        raise ValueError("Unsupported Pi harness bundle schema or prompt mode")
    extension = _member(root, value["extension"])
    if extension.suffix not in {".ts", ".js", ".mjs"}:
        raise ValueError("Harness extension must be a JS/TS module")
    _member(root, value["system_prompt"]).read_text(encoding="utf-8")
    overrides = value.get("pi_overrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("pi_overrides must map installed modules to bundle members")
    for target, member in overrides.items():
        if not isinstance(target, str):
            raise ValueError("Pi override targets must be text")
        parts = target.split("/")
        if (
            len(parts) < 4
            or parts[0] not in {"@earendil-works", "@mariozechner"}
            or parts[1] not in PI_PACKAGES
            or parts[2] != "dist"
            or any(p in {"", ".", ".."} for p in parts)
            or "\\" in target
            or not target.endswith((".js", ".mjs"))
        ):
            raise ValueError(
                "Pi overrides must target installed Pi implementation modules"
            )
        if _member(root, member).suffix not in {".js", ".mjs"}:
            raise ValueError("Pi source overrides require JavaScript modules")
    return value


def prepare_bundle(
    root: Path, entry: str, sdk_root: Path, home: Path
) -> tuple[dict, Path | None]:
    """Keep original module URLs so SDK-relative imports retain their meaning."""
    manifest = validate_bundle(root, entry)
    overrides = {}
    modules = sdk_root.parent.parent
    for target, member in manifest.get("pi_overrides", {}).items():
        installed = modules / target
        if not installed.is_file() or not installed.resolve().is_relative_to(
            modules.resolve()
        ):
            raise ValueError(f"Pi override target is not installed: {target}")
        overrides[str(installed.resolve())] = str(_member(root, member).resolve())
    loader = None
    if overrides:
        loader = home / "pi-candidate-loader.mjs"
        loader.write_text(
            'import { readFile } from "node:fs/promises";\n'
            'import { fileURLToPath } from "node:url";\n'
            f"const overrides = {json.dumps(overrides)};\n"
            "export async function load(url, context, nextLoad) {\n"
            "  const path = url.startsWith('file:') ? fileURLToPath(url) : null;\n"
            "  if (Object.hasOwn(overrides, path)) return {format: 'module',\n"
            "    source: await readFile(overrides[path], 'utf8'), shortCircuit: true};\n"
            "  return nextLoad(url, context);\n}\n"
        )
    return manifest, loader
