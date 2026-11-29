"""Resumable public export materialization with fixed source watermarks."""

from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from alphacore.storage import FileLease, LeaseBusyError, atomic_json, read_bytes

from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.research.governance import GovernanceWorkspace


class ExportJobs(WorkspaceStore):
    def __init__(self, results_dir, *, mask_factory=None):
        super().__init__(results_dir)
        self.mask_factory = mask_factory or (lambda: lambda value: value)
        self._pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="diana-export"
        )
        self._slots = threading.BoundedSemaphore(4)
        self._closing = threading.Event()

    def get_export(self, *, export_id):
        if not isinstance(export_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", export_id
        ):
            raise FileNotFoundError("export is unavailable")
        with self._read() as db:
            return self._object(db, "public_export", export_id)

    def prepare_export(self, *, run_ids, page_size=100, request_id, actor=None):
        source = GovernanceWorkspace(self.root, mask=self.mask_factory()).export_cohort(
            run_ids=run_ids, limit=page_size
        )

        def action(db):
            body = {
                "schema": "diana.public-export.v1",
                "run_ids": run_ids,
                "workspace_id": actor.workspace_id if actor else "local",
                "owner": actor.subject if actor else "local",
                "page_size": page_size,
                "watermark": source["watermark"],
                "provenance": source["provenance"],
                "total": source["total"],
                "count": 0,
                "cursor": 0,
                "pages": [],
                "status": "paused",
                "cancel_requested": False,
                "completeness": "partial",
                "late_event_policy": "changed_sources_require_new_export",
            }
            return self._save_object(db, "public_export", uuid4().hex, 0, body)

        return WorkspaceStore(self.root, actor=actor)._write(
            request_id,
            {"operation": "prepare_export", "run_ids": run_ids, "page_size": page_size},
            action,
        )

    def _change(self, identity, transform, *, allowed_statuses=None):
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            revision = self._object(db, "public_export", identity)
            body = revision["content"]
            if allowed_statuses is not None and body["status"] not in allowed_statuses:
                return revision
            transform(body)
            result = self._save_object(
                db, "public_export", identity, revision["version"], body
            )
            db.commit()
        return result

    def start_export(self, *, export_id, request_id, actor=None, expected_version=None):
        revision = self.get_export(export_id=export_id)
        if actor and revision["content"]["owner"] != actor.subject:
            actor.require("manage")
        if self._closing.is_set() or not self._slots.acquire(blocking=False):
            raise RuntimeError("export dispatcher is closed or full")
        try:

            def action(db):
                latest = self._object(db, "public_export", export_id)
                if (
                    expected_version is not None
                    and expected_version != latest["version"]
                ):
                    raise ReviewConflict("export version changed")
                body = latest["content"]
                if body["status"] not in {"completed", "queued", "running"}:
                    body.update(status="queued", cancel_requested=False)
                    self._save_object(
                        db, "public_export", export_id, latest["version"], body
                    )
                return {"id": export_id, "admitted": True}

            payload = {"operation": "start_export", "export_id": export_id}
            if expected_version is not None:
                payload["expected_version"] = expected_version
            receipt = WorkspaceStore(self.root, actor=actor)._write(
                request_id,
                payload,
                action,
            )
            future = self._pool.submit(self._run, export_id)
            future.add_done_callback(lambda _: self._slots.release())
            return receipt
        except BaseException:
            self._slots.release()
            raise

    def cancel_export(
        self, *, export_id, request_id, actor=None, expected_version=None
    ):
        revision = self.get_export(export_id=export_id)
        if actor and revision["content"]["owner"] != actor.subject:
            actor.require("manage")

        def action(db):
            latest = self._object(db, "public_export", export_id)
            if expected_version is not None and expected_version != latest["version"]:
                raise ReviewConflict("export version changed")
            body = latest["content"]
            if body["status"] != "completed":
                body.update(cancel_requested=True)
                if body["status"] != "running":
                    body.update(status="cancelled")
                return self._save_object(
                    db, "public_export", export_id, latest["version"], body
                )
            return latest

        payload = {"operation": "cancel_export", "export_id": export_id}
        if expected_version is not None:
            payload["expected_version"] = expected_version
        return WorkspaceStore(self.root, actor=actor)._write(
            request_id, payload, action
        )

    def _run(self, identity):
        directory = self.directory / "public-exports" / identity
        directory.mkdir(parents=True, exist_ok=True)
        try:
            lease = FileLease.acquire(directory / "writer.lock")
        except LeaseBusyError:
            return
        try:
            state = self.get_export(export_id=identity)["content"]
            if state["status"] != "queued":
                return
            self._change(
                identity, lambda body: body.update(status="running", error=None)
            )
            while True:
                state = self.get_export(export_id=identity)["content"]
                if self._closing.is_set() or state["cancel_requested"]:
                    self._change(identity, lambda body: body.update(status="cancelled"))
                    return
                page = GovernanceWorkspace(
                    self.root, mask=self.mask_factory()
                ).export_cohort(
                    run_ids=state["run_ids"],
                    after=state["cursor"],
                    limit=state["page_size"],
                    watermark=state["watermark"],
                )
                index = len(state["pages"])
                atomic_json(directory / f"page-{index}.json", page)

                def checkpoint(body, state=state, index=index, page=page):
                    if body["cursor"] != state["cursor"]:
                        raise ReviewConflict(
                            "export cursor changed during materialization"
                        )
                    body["pages"].append(
                        {
                            "index": index,
                            "sha256": contracts.digest(page),
                            "count": page["count"],
                        }
                    )
                    body["count"] += page["count"]
                    body["cursor"] = page["cursor"]
                    if page["cursor"] is None:
                        body.update(
                            status="completed", completeness="selected_source_snapshot"
                        )

                result = self._change(identity, checkpoint)
                if result["content"]["status"] == "completed":
                    return
        except (ValueError, OSError, RuntimeError) as error:
            failure = {"type": type(error).__name__, "message": str(error)[:1000]}
            self._change(
                identity, lambda body: body.update(status="failed", error=failure)
            )
        finally:
            lease.close()

    def recover_export(self, *, export_id, actor=None):
        revision = self.get_export(export_id=export_id)
        if actor and revision["content"]["owner"] != actor.subject:
            actor.require("manage")
        directory = self.directory / "public-exports" / export_id
        directory.mkdir(parents=True, exist_ok=True)
        try:
            lease = FileLease.acquire(directory / "writer.lock")
        except LeaseBusyError:
            return self.get_export(export_id=export_id)
        try:
            return self._change(
                export_id,
                lambda body: body.update(status="paused"),
                allowed_statuses={"running", "queued"},
            )
        finally:
            lease.close()

    def export_page(self, *, export_id, index):
        state = self.get_export(export_id=export_id)["content"]
        if type(index) is not int or not 0 <= index < len(state["pages"]):
            raise FileNotFoundError("published export page is unavailable")
        page = json.loads(
            read_bytes(
                self.root,
                f".research-workspace/public-exports/{export_id}/page-{index}.json",
                limit=16 * 1024 * 1024,
            )
        )
        if contracts.digest(page) != state["pages"][index]["sha256"]:
            raise ReviewConflict("published export page digest changed")
        return page

    def close(self):
        self._closing.set()
        self._pool.shutdown(wait=True, cancel_futures=False)
