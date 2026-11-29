"""Immutable object publication over the canonical public export pages."""

from __future__ import annotations

import re
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from alphacore.storage import FileLease, LeaseBusyError

from alphadiana.results.paths import checked_result_file, require_active_run
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore


class ExportPublications(WorkspaceStore):
    def __init__(self, results_dir, *, exports, targets, actor=None):
        super().__init__(results_dir, actor=actor)
        self.exports, self.targets = exports, targets

    def _get(self, db, publication_id):
        if not isinstance(publication_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", publication_id
        ):
            raise FileNotFoundError("publication is unavailable")
        return self._object(db, "export_publication", publication_id)

    def publication(self, *, publication_id):
        with self._read() as db:
            return self._get(db, publication_id)

    def publications(self):
        return self.objects("export_publication")

    def prepare_publication(self, *, export_id, destination, request_id):
        payload = {
            "operation": "prepare_publication",
            "export_id": export_id,
            "destination": destination,
        }
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        export = self.exports.get_export(export_id=export_id)
        if export["content"]["status"] != "completed":
            raise ValueError("only a completed fixed-source export can be published")
        for run in export["content"]["run_ids"]:
            require_active_run(self.root, run)
        fingerprint = self.targets.fingerprint(destination)
        workspace = self.actor.workspace_id if self.actor else "local"

        def action(db):
            # An immutable identity prevents two requests from assigning different
            # content to the same object prefix.
            body = {
                "schema": "diana.object-publication.v1",
                "export_id": export_id,
                "export_version": export["version"],
                "export_sha256": export["sha256"],
                "destination": destination,
                "target_sha256": fingerprint,
                "workspace_sha256": contracts.digest(workspace),
                "owner": self.actor.subject if self.actor else "local",
                "page_count": len(export["content"]["pages"]),
                "next_object": 0,
                "objects": [],
                "status": "paused",
                "completeness": "partial",
                "cancel_requested": False,
            }
            return self._save_object(db, "export_publication", uuid4().hex, 0, body)

        return self._write(request_id, payload, action)

    def cancel_publication(self, *, publication_id, request_id, expected_version=None):
        def action(db):
            current = self._get(db, publication_id)
            if expected_version is not None and expected_version != current["version"]:
                raise ReviewConflict("publication version changed")
            body = current["content"]
            if body["status"] != "completed":
                body.update(status="cancelled", cancel_requested=True)
                return self._save_object(
                    db, "export_publication", publication_id, current["version"], body
                )
            return current

        return self._write(
            request_id,
            {
                "operation": "cancel_publication",
                "publication_id": publication_id,
                "expected_version": expected_version,
            },
            action,
        )

    def advance_publication(
        self, *, publication_id, request_id, resume=False, expected_version=None
    ):
        """Publish at most one page (or the final manifest) per admitted step."""
        if type(resume) is not bool:
            raise ValueError("resume must be boolean")
        payload = {
            "operation": "advance_publication",
            "publication_id": publication_id,
            "resume": resume,
            "expected_version": expected_version,
        }
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        directory = self.directory / "publication-leases"
        directory.mkdir(exist_ok=True)
        # Validate before using the ID as a filename.
        self.publication(publication_id=publication_id)
        try:
            lease = FileLease.acquire(directory / (publication_id + ".lock"))
        except LeaseBusyError:
            raise ReviewConflict("publication has an active writer") from None
        resources = ExitStack()
        try:
            current = self.publication(publication_id=publication_id)["content"]
            selected_export = self.exports.get_export(export_id=current["export_id"])
            for run in sorted(set(selected_export["content"]["run_ids"])):
                lock = checked_result_file(
                    self.root, Path(".run-leases") / f"{run}.lock"
                )
                lock.parent.mkdir(parents=True, exist_ok=True)
                resources.callback(FileLease.acquire(lock).close)
                require_active_run(self.root, run)

            def admit(db):
                current = self._get(db, publication_id)
                if (
                    expected_version is not None
                    and expected_version != current["version"]
                ):
                    raise ReviewConflict("publication version changed")
                body = current["content"]
                if body["cancel_requested"] and not resume:
                    raise ValueError("cancelled publication requires explicit resume")
                if (
                    self.targets.fingerprint(body["destination"])
                    != body["target_sha256"]
                ):
                    raise ReviewConflict(
                        "object destination changed; prepare a new publication"
                    )
                if body["status"] != "completed":
                    body.update(status="uploading", cancel_requested=False)
                    self._save_object(
                        db,
                        "export_publication",
                        publication_id,
                        current["version"],
                        body,
                    )
                return {"index": body["next_object"]}

            # A crash retains the exact admitted object, rather than allowing a
            # replayed request to advance to a different page.
            step = self._write(
                "publication-object-" + contracts.digest(request_id), payload, admit
            )
            state = self.publication(publication_id=publication_id)["content"]
            index = step["index"]
            if self.targets.fingerprint(state["destination"]) != state["target_sha256"]:
                raise ReviewConflict(
                    "object destination changed; prepare a new publication"
                )
            if state["cancel_requested"]:
                return self._write(
                    request_id, payload, lambda db: self._get(db, publication_id)
                )
            if index < state["next_object"] or state["status"] == "completed":
                return self._write(
                    request_id, payload, lambda db: self._get(db, publication_id)
                )
            export = self.exports.get_export(export_id=state["export_id"])
            if (
                export["sha256"] != state["export_sha256"]
                or export["version"] != state["export_version"]
            ):
                raise ReviewConflict(
                    "fixed export changed after publication preparation"
                )
            prefix = f"{state['workspace_sha256']}/{publication_id}"
            if index < state["page_count"]:
                value = self.exports.export_page(
                    export_id=state["export_id"], index=index
                )
                key = f"{prefix}/page-{index}.json"
            else:
                value = {
                    "schema": "diana.object-export.v1",
                    "projection": "public",
                    "workspace_id": export["content"]["workspace_id"],
                    "export_id": state["export_id"],
                    "export_sha256": state["export_sha256"],
                    "objects": state["objects"],
                    "total": export["content"]["count"],
                    "watermark": export["content"]["watermark"],
                    "provenance": export["content"]["provenance"],
                    "completeness": export["content"]["completeness"],
                    "late_event_policy": export["content"]["late_event_policy"],
                }
                key = f"{prefix}/manifest.json"
            try:
                result = self.targets.put(
                    state["destination"],
                    key=key,
                    content=contracts.canonical(value).encode(),
                )
            except (ValueError, OSError, RuntimeError) as error:
                result = {"status": "failed", "error_type": type(error).__name__}

            def checkpoint(db):
                current = self._get(db, publication_id)
                body = current["content"]
                if body["next_object"] != index:
                    raise ReviewConflict("publication cursor changed")
                body["last_result"] = result
                if result["status"] == "verified":
                    body["objects"].append(
                        {k: result[k] for k in ("key", "sha256", "bytes")}
                    )
                    body["next_object"] += 1
                    if index == body["page_count"]:
                        body.update(
                            status="completed",
                            completeness="verified_selected_source_snapshot",
                        )
                    else:
                        body["status"] = (
                            "cancelled" if body["cancel_requested"] else "paused"
                        )
                else:
                    body["status"] = (
                        "cancelled" if body["cancel_requested"] else result["status"]
                    )
                return self._save_object(
                    db, "export_publication", publication_id, current["version"], body
                )

            return self._write(request_id, payload, checkpoint)
        finally:
            resources.close()
            lease.close()
