"""Versioned native prompt/skill assets and immutable transitive resolutions."""

from __future__ import annotations

import base64
import difflib
import hashlib
import io
import json
import re
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath
from uuid import uuid4

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore

_VARIABLE = re.compile(r"{{\s*([A-Za-z_][A-Za-z0-9_]*|>[A-Za-z_][A-Za-z0-9_]*)\s*}}")
_PROMPT_CONFIG = {
    "model",
    "temperature",
    "top_p",
    "max_tokens",
    "tools",
    "tool_choice",
    "response_format",
}


def _path(name):
    if not isinstance(name, str) or not name or "\\" in name or "\0" in name:
        raise ValueError("asset resource requires a relative POSIX path")
    path = PurePosixPath(name)
    if (
        path.is_absolute()
        or any(p in {"", ".", ".."} for p in name.split("/"))
        or len(name) > 240
    ):
        raise ValueError("asset resource path escapes its bundle")
    return name


def _selector(value):
    if not isinstance(value, dict) or set(value) not in (
        {"id", "version"},
        {"id", "label"},
    ):
        raise ValueError("asset reference requires id and exactly one version or label")
    contracts.text(value["id"], "asset id")
    if "version" in value and (
        type(value["version"]) is not int or value["version"] < 1
    ):
        raise ValueError("asset version must be a positive integer")
    if "label" in value:
        contracts.text(value["label"], "asset label")
    return value


class AssetWorkspace(WorkspaceStore):
    def save_asset(self, *, asset_id, expected_version, content, request_id):
        if not isinstance(content, dict) or content.get("type") not in {
            "text",
            "chat",
            "skill",
        }:
            raise ValueError("asset type must be text, chat or skill")
        kind = "skill" if content["type"] == "skill" else "prompt"
        common = {"type", "name", "folder", "tags"}
        if kind == "prompt":
            if set(content) != common | {"template", "references", "config"}:
                raise ValueError("prompt requires template, references and config")
            if content["type"] == "text":
                contracts.text(content["template"], "prompt template")
            else:
                if not isinstance(content["template"], list) or not content["template"]:
                    raise ValueError("chat template requires messages")
                for message in content["template"]:
                    if not isinstance(message, dict):
                        raise TypeError("chat messages must be objects")
                    if message.get("role") == "placeholder":
                        if set(message) != {"role", "name"}:
                            raise ValueError("message placeholder requires name")
                        contracts.text(message["name"], "message placeholder")
                    elif (
                        set(message) != {"role", "content"}
                        or message["role"] not in {"system", "user", "assistant"}
                        or not isinstance(message["content"], str)
                    ):
                        raise ValueError(
                            "chat template requires system/user/assistant text messages"
                        )
            if not isinstance(content["references"], dict) or any(
                not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k)
                for k in content["references"]
            ):
                raise ValueError("invalid composed reference name")
            for ref in content["references"].values():
                _selector(ref)
            if (
                not isinstance(content["config"], dict)
                or set(content["config"]) - _PROMPT_CONFIG
            ):
                raise ValueError("unsupported prompt configuration")
            strings = (
                [content["template"]]
                if content["type"] == "text"
                else [m["content"] for m in content["template"] if "content" in m]
            )
            for template in strings:
                stripped = _VARIABLE.sub("", template)
                if "{{" in stripped or "}}" in stripped:
                    raise ValueError("malformed template placeholder")
                references = {
                    m[1:] for m in _VARIABLE.findall(template) if m.startswith(">")
                }
                if not references <= set(content["references"]):
                    raise ValueError("composed prompt reference is not declared")
        else:
            if set(content) != common | {"files", "supply_files"}:
                raise ValueError("skill requires files and supply_files")
            files = content["files"]
            if (
                not isinstance(files, dict)
                or not 1 <= len(files) <= 100
                or "SKILL.md" not in files
            ):
                raise ValueError("skill requires SKILL.md and at most 100 resources")
            total = 0
            for name, text in files.items():
                _path(name)
                if not isinstance(text, str) or len(text.encode()) > 256 * 1024:
                    raise ValueError("skill resources must be UTF-8 text up to 256 KiB")
                total += len(text.encode())
            if total > 1024 * 1024:
                raise ValueError("skill bundle exceeds 1 MiB")
            if (
                not isinstance(content["supply_files"], list)
                or len(set(content["supply_files"])) != len(content["supply_files"])
                or not set(content["supply_files"]) <= set(files)
            ):
                raise ValueError(
                    "supplied skill files must be unique available resources"
                )
            if "SKILL.md" not in content["supply_files"]:
                raise ValueError("the skill entrypoint must be supplied")
        contracts.text(content["name"], "asset name")
        if (
            not isinstance(content["folder"], str)
            or not isinstance(content["tags"], list)
            or any(not isinstance(t, str) or not t for t in content["tags"])
        ):
            raise ValueError("asset folder/tags must be text")
        return self._write(
            request_id,
            {
                "operation": "save_asset",
                "id": asset_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_asset_revision(
                db, kind, asset_id, expected_version, content
            ),
        )

    def _asset_event(self, db, content):
        return self._save_object(
            db,
            "asset_event",
            uuid4().hex,
            0,
            {
                "schema": "diana.asset-event.v1",
                "editing_authority": "workspace",
                "created_at": datetime.now(timezone.utc).isoformat(),
                **content,
            },
        )

    def _save_asset_revision(self, db, kind, asset_id, expected_version, content):
        revision = self._save_object(db, kind, asset_id, expected_version, content)
        self._asset_event(
            db,
            {
                "event_type": "asset_revision",
                "asset_id": asset_id,
                "asset_kind": kind,
                "asset_version": revision["version"],
                "asset_sha256": revision["sha256"],
            },
        )
        return revision

    def asset_events(self):
        return self.objects("asset_event")

    def import_skill(
        self, *, asset_id, expected_version, name, archive_base64, request_id
    ):
        if not isinstance(archive_base64, str) or len(archive_base64) > 2 * 1024 * 1024:
            raise ValueError("skill archive exceeds size limit")
        files = {}
        with zipfile.ZipFile(
            io.BytesIO(base64.b64decode(archive_base64, validate=True))
        ) as archive:
            entries = archive.infolist()
            if len(entries) > 100 or sum(e.file_size for e in entries) > 1024 * 1024:
                raise ValueError("skill archive exceeds entry/expanded size limit")
            for entry in entries:
                name_in_archive = entry.filename.rstrip("/")
                _path(name_in_archive)
                mode = entry.external_attr >> 16
                if stat.S_ISLNK(mode) or entry.flag_bits & 1:
                    raise ValueError(
                        "skill archives cannot contain links or encrypted resources"
                    )
                if entry.is_dir():
                    continue
                if entry.filename in files:
                    raise ValueError("duplicate archive resource")
                files[entry.filename] = archive.read(entry).decode("utf-8")
        return self.save_asset(
            asset_id=asset_id,
            expected_version=expected_version,
            content={
                "type": "skill",
                "name": name,
                "folder": "",
                "tags": [],
                "files": files,
                "supply_files": ["SKILL.md"],
            },
            request_id=request_id,
        )

    def assets(self, *, kind="prompt"):
        if kind not in {"prompt", "skill"}:
            raise ValueError("unknown asset kind")
        return self.objects(kind)

    def label_asset(
        self,
        *,
        kind,
        asset_id,
        label,
        version,
        expected_version,
        protected=False,
        request_id,
    ):
        if kind not in {"prompt", "skill"} or type(protected) is not bool:
            raise ValueError("invalid asset kind or protected state")
        contracts.text(label, "label")
        if self.actor is not None and protected:
            self.actor.require("manage")

        def action(db):
            current = db.execute(
                "SELECT version,protected FROM labels WHERE kind=? AND asset_id=? AND name=?",
                (kind, asset_id, label),
            ).fetchone()
            if current and current["protected"] and self.actor is not None:
                self.actor.require("manage")
            if (current["version"] if current else 0) != expected_version:
                raise ReviewConflict("Asset label changed; reload before moving it")
            asset = self._object(db, kind, asset_id, version)
            db.execute(
                "INSERT INTO labels VALUES (?,?,?,?,?) ON CONFLICT(kind,asset_id,name) DO UPDATE SET version=excluded.version,protected=excluded.protected",
                (kind, label, asset_id, version, int(protected)),
            )
            self._asset_event(
                db,
                {
                    "event_type": "label_moved",
                    "asset_id": asset_id,
                    "asset_kind": kind,
                    "asset_version": version,
                    "asset_sha256": asset["sha256"],
                    "label": label,
                    "previous_version": current["version"] if current else None,
                },
            )
            return {
                "kind": kind,
                "id": asset_id,
                "label": label,
                "version": version,
                "protected": protected,
            }

        return self._write(
            request_id,
            {
                "operation": "label_asset",
                "kind": kind,
                "asset_id": asset_id,
                "label": label,
                "version": version,
                "expected_version": expected_version,
                "protected": protected,
            },
            action,
        )

    def asset_history(self, *, kind, asset_id):
        if kind not in {"prompt", "skill"}:
            raise ValueError("unknown asset kind")
        return self.object_history(kind, asset_id)

    def asset_diff(self, *, kind, asset_id, before, after):
        with self._read() as db:
            a, b = (
                self._object(db, kind, asset_id, version)["content"]
                for version in (before, after)
            )
        return {
            "diff": "".join(
                difflib.unified_diff(
                    json.dumps(a, indent=2, ensure_ascii=False).splitlines(True),
                    json.dumps(b, indent=2, ensure_ascii=False).splitlines(True),
                    fromfile=f"v{before}",
                    tofile=f"v{after}",
                )
            )
        }

    def resolve_assets(
        self, *, prompt, variables, skills=None, config=None, consumer="studio_llm"
    ):
        return self._resolve_assets(
            prompt=prompt,
            variables=variables,
            skills=skills,
            config=config,
            consumer=consumer,
        )

    def _resolve_assets(
        self,
        *,
        prompt,
        variables,
        skills=None,
        config=None,
        consumer="studio_llm",
        frozen=None,
    ):
        _selector(prompt)
        if (
            consumer != "studio_llm"
            or not isinstance(variables, dict)
            or not isinstance(config or {}, dict)
        ):
            raise ValueError("unsupported asset consumer or variables/config")
        if set(config or {}) - _PROMPT_CONFIG:
            raise ValueError("unsupported consumer configuration")
        lineage, active, merged_config = {}, set(), {}
        bindings = []
        supplied_variables = set()
        with self._read() as db:
            db.execute("BEGIN")

            def selected(kind, ref):
                _selector(ref)
                if frozen is not None:
                    matches = [
                        b
                        for b in frozen["bindings"]
                        if b["kind"] == kind and b["selector"] == ref
                    ]
                    if len(matches) != 1:
                        raise ValueError(
                            "Selected trial does not retain this asset binding"
                        )
                    identity = matches[0]["resolved"]
                    candidates = [
                        r
                        for r in frozen["lineage"]
                        if r["id"] == identity["id"]
                        and r["version"] == identity["version"]
                        and r["sha256"] == identity["sha256"]
                    ]
                    if len(candidates) != 1:
                        raise ValueError("Selected trial asset lineage is ambiguous")
                    resolved = candidates[0]
                    if contracts.digest(resolved["content"]) != resolved["sha256"]:
                        raise ValueError("Selected trial asset content changed")
                    version = resolved["version"]
                elif "version" in ref:
                    version = ref["version"]
                else:
                    label = db.execute(
                        "SELECT version FROM labels WHERE kind=? AND asset_id=? AND name=?",
                        (kind, ref["id"], ref["label"]),
                    ).fetchone()
                    if label is None:
                        raise FileNotFoundError("required asset label is unavailable")
                    version = label["version"]
                if frozen is None:
                    resolved = self._object(db, kind, ref["id"], version)
                binding = {
                    "kind": kind,
                    "selector": ref,
                    "resolved": {k: resolved[k] for k in ("id", "version", "sha256")},
                }
                if binding not in bindings:
                    bindings.append(binding)
                lineage[f"{kind}:{ref['id']}:{version}"] = resolved
                return resolved

            def render_text(template, references):
                def substitute(match):
                    token = match.group(1)
                    if token.startswith(">"):
                        dependency = render_prompt(references[token[1:]])
                        if dependency["type"] != "text":
                            raise ValueError(
                                "only a text prompt can be composed into message content"
                            )
                        return dependency["rendered"]
                    if token not in variables or not isinstance(
                        variables[token], (str, int, float, bool)
                    ):
                        raise ValueError(
                            f"missing or non-scalar prompt variable: {token}"
                        )
                    supplied_variables.add(token)
                    return str(variables[token])

                return _VARIABLE.sub(substitute, template)

            def render_prompt(ref):
                asset = selected("prompt", ref)
                key = f"{asset['id']}:{asset['version']}"
                if key in active or len(active) >= 32:
                    raise ValueError("prompt composition cycle/depth limit")
                active.add(key)
                content = asset["content"]
                for name, value in content["config"].items():
                    if name in merged_config and merged_config[name] != value:
                        raise ValueError(
                            f"composed prompt configuration conflict: {name}"
                        )
                    merged_config[name] = value
                if content["type"] == "text":
                    result = {
                        "type": "text",
                        "rendered": render_text(
                            content["template"], content["references"]
                        ),
                    }
                else:
                    messages = []
                    for message in content["template"]:
                        if message["role"] == "placeholder":
                            name = message["name"]
                            if name not in variables or not isinstance(
                                variables[name], list
                            ):
                                raise ValueError(
                                    f"missing message-placeholder variable: {name}"
                                )
                            for item in variables[name]:
                                if (
                                    not isinstance(item, dict)
                                    or set(item) != {"role", "content"}
                                    or item["role"]
                                    not in {"user", "assistant", "system"}
                                    or not isinstance(item["content"], str)
                                ):
                                    raise ValueError(
                                        "invalid message-placeholder content"
                                    )
                                messages.append(dict(item))
                            supplied_variables.add(name)
                        else:
                            messages.append(
                                {
                                    "role": message["role"],
                                    "content": render_text(
                                        message["content"], content["references"]
                                    ),
                                }
                            )
                    result = {"type": "chat", "rendered": messages}
                active.remove(key)
                return result

            rendered = render_prompt(prompt)
            if set(variables) != supplied_variables:
                raise ValueError("unused prompt variables are not admitted")
            overlap = set(merged_config) & set(config or {})
            if overlap:
                raise ValueError(
                    "prompt and consumer both declare configuration: "
                    + ", ".join(sorted(overlap))
                )
            messages = (
                [{"role": "user", "content": rendered["rendered"]}]
                if rendered["type"] == "text"
                else rendered["rendered"]
            )
            skill_evidence = []
            if not isinstance(skills or [], list) or len(skills or []) > 20:
                raise ValueError("skills must be a list with at most 20 bundles")
            for ref in skills or []:
                skill = selected("skill", ref)
                content = skill["content"]
                supplied = content["supply_files"]
                text = "\n\n".join(
                    f"[{name}]\n{content['files'][name]}" for name in supplied
                )
                messages.insert(
                    0,
                    {
                        "role": "system",
                        "content": "Runtime skill resources (scripts are source text):\n"
                        + text,
                    },
                )
                skill_evidence.append(
                    {
                        "id": skill["id"],
                        "version": skill["version"],
                        "available": sorted(content["files"]),
                        "loaded": sorted(content["files"]),
                        "supplied": list(supplied),
                        "file_digests": {
                            name: hashlib.sha256(value.encode()).hexdigest()
                            for name, value in content["files"].items()
                        },
                    }
                )
        body = {
            "schema": "diana.resolved-assets.v1",
            "consumer": consumer,
            "messages": messages,
            "config": {**merged_config, **(config or {})},
            "lineage": list(lineage.values()),
            "bindings": bindings,
            "skills": skill_evidence,
            "fallback": "disabled",
            "editing_authority": "workspace",
        }
        encoded = contracts.canonical(body)
        if len(encoded.encode()) > 2 * 1024 * 1024:
            raise ValueError("resolved prompt exceeds context admission size limit")
        return {"sha256": contracts.digest(body), "content": body}
