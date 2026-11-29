"""Native Studio preparation; all labels resolve before an execution is admitted."""

from __future__ import annotations

import json
from uuid import uuid4

from alphadiana.harness.studio.generation import admit, budget, connection
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.services.research.assets import AssetWorkspace, _selector


class StudioWorkspace(AssetWorkspace):
    def trial_selections(self):
        return self.objects("trial_selection")

    def select_trial_variant(
        self, *, trial_id, variant_name, selection_id, expected_version, request_id
    ):
        def action(db):
            row = db.execute(
                "SELECT * FROM executions WHERE id=?", (trial_id,)
            ).fetchone()
            if row is None:
                raise FileNotFoundError("Trial is unavailable")
            trial = json.loads(row["body"])
            if row["kind"] != "trial" or row["status"] != "completed":
                raise ReviewConflict("Choose a completed retained trial")
            if self.actor is not None and trial["owner"] != self.actor.subject:
                self.actor.require("manage")
            variants = [v for v in trial["variants"] if v["name"] == variant_name]
            results = [r for r in trial["results"] if r["name"] == variant_name]
            if (
                len(variants) != 1
                or len(results) != 1
                or results[0].get("validation_error")
            ):
                raise ValueError("Choose one successfully completed variant")
            variant = variants[0]
            if "recipe" not in variant:
                raise ValueError(
                    "This historical trial has no retained template recipe"
                )
            content = {
                "schema": "diana.trial-selection.v1",
                "name": trial["name"] + " · " + variant_name,
                "trial_id": trial_id,
                "variant_name": variant_name,
                "manifest_sha256": variant["manifest"]["sha256"],
                "result_sha256": contracts.digest(results[0]),
                "result": results[0],
                "recipe": variant["recipe"],
                "manifest": variant["manifest"],
                "owner": self.actor.subject if self.actor else "local",
            }
            return self._save_object(
                db, "trial_selection", selection_id, expected_version, content
            )

        return self._write(
            request_id,
            {
                "operation": "select_trial_variant",
                "trial_id": trial_id,
                "variant_name": variant_name,
                "selection_id": selection_id,
                "expected_version": expected_version,
            },
            action,
        )

    def open_generation(self, *, source):
        from alphadiana.results.review.evidence import public_record, resolve

        record = resolve(self.root, source)
        public = public_record(source, record, detail=True, mask=self.mask)
        messages = public.get("request_messages")
        if (
            not isinstance(messages, list)
            or not messages
            or any(
                not isinstance(m, dict)
                or m.get("role") not in {"system", "user", "assistant"}
                or not isinstance(m.get("content"), str)
                for m in messages
            )
        ):
            raise ValueError(
                "This source does not retain a supported text/chat generation request"
            )
        assets = (record.get("metadata") or {}).get("resolved_assets") or {}
        captured = assets.get("content", {}).get("config", {})
        draft = {
            "type": "chat",
            "name": "From " + public["task_id"],
            "folder": "from-evidence",
            "tags": ["source:" + source["sha256"]],
            "template": [
                {"role": m["role"], "content": m["content"]} for m in messages
            ],
            "references": {},
            "config": captured,
        }
        return {
            "source": source,
            "draft": self.mask(draft),
            "authority": "new_workspace_asset",
            "source_request_sha256": contracts.digest(messages),
        }

    def save_connection(self, *, connection_id, expected_version, content, request_id):
        connection(content)
        if self.actor is not None:
            self.actor.require("manage")
        return self._write(
            request_id,
            {
                "operation": "save_connection",
                "id": connection_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_object(
                db, "connection", connection_id, expected_version, content
            ),
        )

    def connections(self):
        return self.objects("connection")

    def prepare_trial(self, *, name, variants, limits, request_id):
        contracts.text(name, "trial name")
        if not isinstance(variants, list) or not 1 <= len(variants) <= 8:
            raise ValueError("trial requires 1–8 explicit variants")
        budget(limits, calls=len(variants))
        prepared = [self._prepare_variant(variant, limits) for variant in variants]
        if len({v["name"] for v in prepared}) != len(prepared):
            raise ValueError("trial variant names must be unique")

        def action(db):
            identity = uuid4().hex
            body = {
                "id": identity,
                "kind": "trial",
                "name": name,
                "variants": prepared,
                "limits": limits,
                "results": [],
                "dispatched": [],
                "owner": self.actor.subject if self.actor else "local",
            }
            db.execute(
                "INSERT INTO executions VALUES (?,?,?,'prepared',0)",
                (identity, "trial", contracts.canonical(body)),
            )
            return {**body, "status": "prepared"}

        return self._write(
            request_id,
            {
                "operation": "prepare_trial",
                "name": name,
                "variants": variants,
                "limits": limits,
            },
            action,
        )

    def _prepare_variant(self, variant, limits):
        if isinstance(variant, dict) and set(variant) == {
            "name",
            "selection",
            "variables",
        }:
            selector = _selector(variant["selection"])
            if "version" not in selector:
                raise ValueError("Selected trials require an exact selection version")
            with self._read() as db:
                selected = self._object(
                    db, "trial_selection", selector["id"], selector["version"]
                )
            content = selected["content"]
            if contracts.digest(content) != selected["sha256"]:
                raise ValueError("Selected trial content changed")
            recipe = content["recipe"]
            original = content["manifest"]["content"]
            assets = self._resolve_assets(
                prompt=recipe["prompt"],
                skills=recipe["skills"],
                config=recipe["config"],
                variables={**recipe["variables"], **variant["variables"]},
                frozen=original["assets"]["content"],
            )
            body = {"assets": assets, "connection": original["connection"]}
            manifest = {"sha256": contracts.digest(body), "content": body}
            admit(manifest, limits, request_id="selected-trial-preparation-only")
            return {
                "name": variant["name"],
                "manifest": manifest,
                "selection": {
                    "id": selected["id"],
                    "version": selected["version"],
                    "sha256": selected["sha256"],
                },
            }
        if not isinstance(variant, dict) or set(variant) != {
            "name",
            "prompt",
            "variables",
            "skills",
            "config",
            "connection",
        }:
            raise ValueError(
                "variant requires name, prompt, variables, skills, config and connection"
            )
        contracts.text(variant["name"], "variant name")
        selector = _selector(variant["connection"])
        if "version" not in selector:
            raise ValueError("connections require an exact version")
        with self._read() as db:
            provider = self._object(
                db, "connection", selector["id"], selector["version"]
            )
        assets = self.resolve_assets(
            prompt=variant["prompt"],
            variables=variant["variables"],
            skills=variant["skills"],
            config=variant["config"],
        )
        content = {"assets": assets, "connection": provider}
        manifest = {"sha256": contracts.digest(content), "content": content}
        admit(manifest, limits, request_id="preparation-only")
        return {"name": variant["name"], "manifest": manifest, "recipe": variant}
