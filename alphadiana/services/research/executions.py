"""Bounded background native executions with durable admission and event replay.

Benchmark experiments still use Diana's JobManager/Runner. This owner handles
single-generation Studio/assistant work and never automatically replays a
possibly dispatched provider request after a restart.
"""

from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from alphacore.storage import FileLease, LeaseBusyError

from alphadiana.harness.studio.generation import GenerationControl, generate
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore


def _utc():
    return datetime.now(timezone.utc).isoformat()


class NativeExecutions(WorkspaceStore):
    def __init__(
        self,
        results_dir,
        *,
        resolve_credential,
        validate_connection=None,
        validate_actor=None,
        assistant_query=None,
    ):
        super().__init__(results_dir)
        self.resolve_credential = resolve_credential
        self.validate_connection = validate_connection or (lambda content: None)
        self.validate_actor = validate_actor or (lambda context: None)
        self.assistant_query = assistant_query
        self._pool = ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="diana-studio"
        )
        self._slots = threading.BoundedSemaphore(16)
        self._controls = {}
        self._lock = threading.Lock()
        self._closing = threading.Event()

    @staticmethod
    def _row(db, identity):
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{32}", identity):
            raise FileNotFoundError("execution is unavailable")
        row = db.execute("SELECT * FROM executions WHERE id=?", (identity,)).fetchone()
        if row is None:
            raise FileNotFoundError("execution is unavailable")
        return row

    def get_execution(self, *, execution_id):
        with self._read() as db:
            row = self._row(db, execution_id)
            result = {
                **json.loads(row["body"]),
                "status": row["status"],
                "cancel_requested": bool(row["cancel_requested"]),
                "event_cursor": db.execute(
                    "SELECT COALESCE(MAX(sequence),0) FROM execution_events WHERE execution_id=?",
                    (execution_id,),
                ).fetchone()[0],
            }
        return result

    def list_executions(self, *, kind=None):
        with self._read() as db:
            ids = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM executions WHERE (? IS NULL OR kind=?) ORDER BY rowid DESC LIMIT 200",
                    (kind, kind),
                )
            ]
        return [self.get_execution(execution_id=i) for i in ids]

    @staticmethod
    def _event(db, identity, body):
        count = db.execute(
            "SELECT COUNT(*),COALESCE(MAX(sequence),0) FROM execution_events WHERE execution_id=?",
            (identity,),
        ).fetchone()
        if count[0] >= 20000:
            raise ValueError("execution event limit reached")
        db.execute(
            "INSERT INTO execution_events VALUES (?,?,?)",
            (identity, count[1] + 1, contracts.canonical(body)),
        )

    def execution_events(self, *, execution_id, after=0, limit=100):
        if (
            type(after) is not int
            or after < 0
            or type(limit) is not int
            or not 1 <= limit <= 1000
        ):
            raise ValueError("invalid execution-event cursor or limit")
        with self._read() as db:
            self._row(db, execution_id)
            events = [
                {"sequence": r["sequence"], **json.loads(r["body"])}
                for r in db.execute(
                    "SELECT sequence,body FROM execution_events WHERE execution_id=? AND sequence>? ORDER BY sequence LIMIT ?",
                    (execution_id, after, limit),
                )
            ]
        return {"items": events, "cursor": events[-1]["sequence"] if events else after}

    def start_execution(self, *, execution_id, request_id, actor=None):
        import importlib.util

        if importlib.util.find_spec("openai") is None:
            raise RuntimeError("The optional Studio provider SDK is unavailable")
        if self._closing.is_set():
            raise RuntimeError("execution dispatcher is closed")
        if not self._slots.acquire(blocking=False):
            raise RuntimeError("native execution queue is full")
        try:
            prepared = self.get_execution(execution_id=execution_id)
            if actor is not None and prepared["owner"] != actor.subject:
                actor.require("manage")
            for variant in prepared["variants"]:
                connection = variant["manifest"]["content"]["connection"]["content"]
                self.validate_connection(connection)
                ref = connection["credential_ref"]
                if not self.resolve_credential(ref):
                    raise ValueError("connection credential reference is unavailable")

            def action(db):
                row = self._row(db, execution_id)
                if row["status"] == "prepared":
                    directory = self.directory / "execution-leases"
                    directory.mkdir(exist_ok=True)
                    try:
                        probe = FileLease.acquire(directory / f"{execution_id}.lock")
                    except LeaseBusyError as error:
                        raise ReviewConflict(
                            "Previous turn is still finishing; retry start"
                        ) from error
                    probe.close()
                    body = json.loads(row["body"])
                    body["execution_actor"] = {
                        **(actor.public() if actor else {}),
                        "credential_id": actor.credential_id if actor else "local",
                    }
                    db.execute(
                        "UPDATE executions SET status='queued',body=? WHERE id=?",
                        (contracts.canonical(body), execution_id),
                    )
                elif row["status"] in {"uncertain", "interrupted"}:
                    raise ReviewConflict(
                        "Execution may have dispatched; reconcile its retained evidence before starting another request"
                    )
                return {"id": execution_id, "admitted": True}

            store = WorkspaceStore(self.root, actor=actor)
            receipt = store._write(
                request_id, {"operation": "start_execution", "id": execution_id}, action
            )
            future = self._pool.submit(self._run, execution_id)
            future.add_done_callback(lambda _: self._slots.release())
            return receipt
        except BaseException:
            self._slots.release()
            raise

    def cancel_execution(self, *, execution_id, request_id, actor=None):
        row = self.get_execution(execution_id=execution_id)
        if actor is not None and row["owner"] != actor.subject:
            actor.require("manage")

        def action(db):
            current = self._row(db, execution_id)
            if current["status"] in {"prepared", "queued"}:
                db.execute(
                    "UPDATE executions SET status='cancelled',cancel_requested=1 WHERE id=?",
                    (execution_id,),
                )
            elif current["status"] == "running":
                db.execute(
                    "UPDATE executions SET cancel_requested=1 WHERE id=?",
                    (execution_id,),
                )
            self._event(
                db, execution_id, {"kind": "cancellation_requested", "at": _utc()}
            )
            return {"id": execution_id, "cancel_requested": True}

        result = WorkspaceStore(self.root, actor=actor)._write(
            request_id, {"operation": "cancel_execution", "id": execution_id}, action
        )
        current = self.get_execution(execution_id=execution_id)
        if current["kind"] == "evaluator" and current["status"] == "cancelled":
            from alphadiana.services.research.evaluators import fail_pending_evaluations

            fail_pending_evaluations(self, current, "cancelled")
        with self._lock:
            control = self._controls.get(execution_id)
            if control:
                control.cancel.set()
        return result

    def recover_execution(self, *, execution_id):
        self.get_execution(execution_id=execution_id)
        directory = self.directory / "execution-leases"
        directory.mkdir(exist_ok=True)
        try:
            lease = FileLease.acquire(directory / f"{execution_id}.lock")
        except LeaseBusyError:
            return self.get_execution(execution_id=execution_id)
        try:
            with self._read() as db:
                db.execute("BEGIN IMMEDIATE")
                row = self._row(db, execution_id)
                if row["status"] == "running":
                    db.execute(
                        "UPDATE executions SET status='uncertain' WHERE id=?",
                        (execution_id,),
                    )
                    self._event(
                        db,
                        execution_id,
                        {"kind": "restart_reconciliation_required", "at": _utc()},
                    )
                db.commit()
        finally:
            lease.close()
        return self.get_execution(execution_id=execution_id)

    def _run(self, identity):
        if self._closing.is_set():
            return
        directory = self.directory / "execution-leases"
        directory.mkdir(exist_ok=True)
        try:
            lease = FileLease.acquire(directory / f"{identity}.lock")
        except LeaseBusyError:
            return
        control = None
        status = "uncertain"
        secrets = []
        try:
            with self._read() as db:
                db.execute("BEGIN IMMEDIATE")
                row = self._row(db, identity)
                if (
                    self._closing.is_set()
                    or row["status"] != "queued"
                    or row["cancel_requested"]
                ):
                    db.rollback()
                    return
                body = json.loads(row["body"])
                body["started_at"] = _utc()
                db.execute(
                    "UPDATE executions SET status='running',body=? WHERE id=?",
                    (contracts.canonical(body), identity),
                )
                self._event(
                    db,
                    identity,
                    {"kind": "execution_started", "at": body["started_at"]},
                )
                db.commit()
            control = GenerationControl(seconds=body["limits"]["deadline_seconds"])
            with self._lock:
                if self._closing.is_set():
                    control.cancel.set()
                self._controls[identity] = control
            if body["kind"] == "assistant":
                from alphadiana.services.research.conversations import run_turn

                run_turn(self, identity, body, control, secrets)
            for index, variant in enumerate(
                [] if body["kind"] == "assistant" else body["variants"]
            ):
                control.check()
                provider = variant["manifest"]["content"]["connection"]["content"]
                self.validate_connection(provider)
                secret = self.resolve_credential(provider["credential_ref"])
                secrets.append(secret)
                with self._read() as db:
                    db.execute("BEGIN IMMEDIATE")
                    current = self._row(db, identity)
                    if current["cancel_requested"]:
                        control.cancel.set()
                        control.check()
                    if len(body["dispatched"]) >= body["limits"]["max_calls"]:
                        raise ValueError("execution call budget exhausted")
                    request_id = f"{identity}:{index}"
                    body["dispatched"].append(
                        {
                            "request_id": request_id,
                            "at": _utc(),
                            "manifest_sha256": variant["manifest"]["sha256"],
                        }
                    )
                    db.execute(
                        "UPDATE executions SET body=? WHERE id=?",
                        (contracts.canonical(body), identity),
                    )
                    self._event(
                        db,
                        identity,
                        {
                            "kind": "generation_admitted",
                            "request_id": request_id,
                            "at": _utc(),
                        },
                    )
                    db.commit()

                def observe(event):
                    with self._read() as db:
                        db.execute("BEGIN IMMEDIATE")
                        self._event(db, identity, event)
                        db.commit()

                result = generate(
                    variant["manifest"],
                    body["limits"],
                    request_id=request_id,
                    secret=secret,
                    control=control,
                    observer=observe,
                )
                if body["kind"] == "evaluator":
                    from alphadiana.services.research.evaluators import (
                        complete_evaluation,
                    )

                    result["evaluation"] = complete_evaluation(self, result, variant)
                body["results"].append({"name": variant["name"], **result})
                with self._read() as db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute(
                        "UPDATE executions SET body=? WHERE id=?",
                        (contracts.canonical(body), identity),
                    )
                    self._event(
                        db,
                        identity,
                        {
                            "kind": "assistant_message",
                            "request_id": request_id,
                            "content": result["content"],
                            "usage": result["usage"],
                        },
                    )
                    db.commit()
            with self._read() as db:
                if self._row(db, identity)["cancel_requested"]:
                    control.cancel.set()
            status = (
                "cancelled"
                if control.cancel.is_set()
                else "invalid_output"
                if any(
                    r.get("validation_error")
                    for r in body["results"][body.get("turn_result_start", 0) :]
                )
                else "completed"
            )
        except Exception as exc:  # noqa: BLE001 - isolate and persist background task failures.
            status = "cancelled" if isinstance(exc, InterruptedError) else "failed"
            if "body" not in locals():
                return
            message = str(exc)
            for secret in secrets:
                if secret:
                    message = message.replace(secret, "<redacted>")
            if body["kind"] == "evaluator":
                from alphadiana.services.research.evaluators import (
                    fail_pending_evaluations,
                )

                fail_pending_evaluations(self, body, type(exc).__name__)
            body["error"] = {
                "type": type(exc).__name__,
                "message": message[:2000],
                "provider_completion": "unknown"
                if body["dispatched"]
                else "not_dispatched",
            }
            from alphacore.generation.response_identity import response_identity

            provider_identity = response_identity(
                getattr(getattr(exc, "response", None), "headers", None)
            )
            if provider_identity:
                body["error"]["response_identity"] = provider_identity
        finally:
            try:
                if "body" in locals():
                    body["ended_at"] = _utc()
                    with self._read() as db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute(
                            "UPDATE executions SET body=?,status=? WHERE id=?",
                            (contracts.canonical(body), status, identity),
                        )
                        self._event(
                            db,
                            identity,
                            {
                                "kind": "execution_finished",
                                "status": status,
                                "at": body["ended_at"],
                            },
                        )
                        db.commit()
            finally:
                with self._lock:
                    self._controls.pop(identity, None)
                lease.close()

    def _checkpoint(self, identity, body, event, *, check_cancel=True):
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            current = self._row(db, identity)
            if check_cancel and current["cancel_requested"]:
                raise InterruptedError("generation was cancelled")
            db.execute(
                "UPDATE executions SET body=? WHERE id=?",
                (contracts.canonical(body), identity),
            )
            self._event(db, identity, event)
            db.commit()

    def close(self):
        """Stop active generation and leave queued requests for explicit restart."""
        with self._lock:
            self._closing.set()
            for control in self._controls.values():
                control.cancel.set()
        self._pool.shutdown(wait=True, cancel_futures=False)
