"""Native workspace persistence, immutable revisions and mutation receipts.

Review, Studio, monitoring and experiment owners share this transaction boundary.
Credential authority remains in Core; provider keys are never persisted here.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from alphadiana.results.paths import checked_result_file
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict

SCHEMA_VERSION = 3
MAX_CONTENT_BYTES = 8 * 1024 * 1024


class WorkspaceStore:
    def __init__(self, results_dir, *, actor=None, mask=None):
        self._preview_only = False
        self.actor = actor
        self.mask = mask or (lambda value: value)
        self.root = Path(results_dir).expanduser().resolve()
        self.directory = checked_result_file(
            self.root, Path(".research-workspace/review.sqlite3")
        ).parent
        self.directory.mkdir(parents=True, exist_ok=True)
        os.chmod(self.directory, 0o700)
        self.path = self.directory / "review.sqlite3"
        with self._read() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in {0, 1, 2, SCHEMA_VERSION}:
                raise ValueError("Unsupported review workspace schema")
            if version >= 2:
                expected = {
                    "rubrics",
                    "queues",
                    "items",
                    "reviews",
                    "cases",
                    "freezes",
                    "receipts",
                    "objects",
                    "labels",
                    "events",
                    "executions",
                    "execution_events",
                    "deliveries",
                }
                if version == SCHEMA_VERSION:
                    expected.add("observation_index_entries")
                actual = {
                    row[0]
                    for row in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                if not expected <= actual:
                    raise ValueError(
                        "Workspace schema is incomplete; restore a checked backup"
                    )
                if version == SCHEMA_VERSION:
                    os.chmod(self.path, 0o600)
                    return
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rubrics (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS queues (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS items (
                    queue_id TEXT NOT NULL, position INTEGER NOT NULL, source TEXT NOT NULL,
                    snapshot TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
                    draft TEXT, accepted_id TEXT,
                    PRIMARY KEY(queue_id, position));
                CREATE TABLE IF NOT EXISTS reviews (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(id, version));
                CREATE TABLE IF NOT EXISTS freezes (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS receipts (
                    id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, response TEXT NOT NULL);
            """)
            db.executescript("""
                CREATE TABLE IF NOT EXISTS objects (kind TEXT NOT NULL,id TEXT NOT NULL,version INTEGER NOT NULL,body TEXT NOT NULL,PRIMARY KEY(kind,id,version));
                CREATE TABLE IF NOT EXISTS labels (kind TEXT NOT NULL,name TEXT NOT NULL,asset_id TEXT NOT NULL,version INTEGER NOT NULL,protected INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(kind,asset_id,name));
                CREATE TABLE IF NOT EXISTS events (sequence INTEGER PRIMARY KEY AUTOINCREMENT,operation TEXT NOT NULL,subject TEXT NOT NULL,credential_id TEXT NOT NULL,result_digest TEXT NOT NULL,created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS executions (id TEXT PRIMARY KEY,kind TEXT NOT NULL,body TEXT NOT NULL,status TEXT NOT NULL,cancel_requested INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS execution_events (execution_id TEXT NOT NULL,sequence INTEGER NOT NULL,body TEXT NOT NULL,PRIMARY KEY(execution_id,sequence));
                CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY,body TEXT NOT NULL,status TEXT NOT NULL);
            """)
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS observation_index_entries ("
                    "trace_id TEXT NOT NULL,span_id TEXT NOT NULL,"
                    "observed_ns INTEGER NOT NULL,body TEXT NOT NULL,"
                    "PRIMARY KEY(trace_id,span_id))"
                )
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        os.chmod(self.path, 0o600)

    def _connect(self):
        checked_result_file(self.root, self.path.relative_to(self.root))
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def _read(self):
        db = self._connect()
        try:
            yield db
        finally:
            db.close()

    def _write(self, request_id, payload, action):
        contracts.text(request_id, "request_id")
        if len(request_id) > 200:
            raise ValueError("request_id exceeds 200 characters")
        encoded = contracts.canonical(payload)
        if len(encoded.encode()) > MAX_CONTENT_BYTES:
            raise ValueError("workspace request exceeds size limit")
        subject = self.actor.subject if self.actor is not None else "local"
        credential = self.actor.credential_id if self.actor is not None else "local"
        if subject != "local":
            request_id = subject + ":" + request_id
        request_hash = contracts.digest({"subject": subject, "payload": payload})
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._preview_only:
                try:
                    return action(db)
                finally:
                    db.rollback()
            try:
                receipt = db.execute(
                    "SELECT * FROM receipts WHERE id=?", (request_id,)
                ).fetchone()
                if receipt:
                    if receipt["request_hash"] not in (
                        {request_hash, contracts.digest(payload)}
                        if subject == "local"
                        else {request_hash}
                    ):
                        raise ReviewConflict(
                            "request_id already belongs to different content"
                        )
                    response = json.loads(receipt["response"])
                else:
                    response = action(db)
                    db.execute(
                        "INSERT INTO events(operation,subject,credential_id,result_digest,created_at) VALUES (?,?,?,?,?)",
                        (
                            payload.get("operation", "unknown"),
                            subject,
                            credential,
                            contracts.digest(response),
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    db.execute(
                        "INSERT INTO receipts VALUES (?, ?, ?)",
                        (request_id, request_hash, contracts.canonical(response)),
                    )
                db.commit()
                return response
            except BaseException:
                db.rollback()
                raise

    def retained_receipt(self, request_id, payload):
        subject = self.actor.subject if self.actor is not None else "local"
        identity = request_id if subject == "local" else subject + ":" + request_id
        hashes = {contracts.digest({"subject": subject, "payload": payload})}
        if subject == "local":
            hashes.add(contracts.digest(payload))
        with self._read() as db:
            row = db.execute(
                "SELECT request_hash,response FROM receipts WHERE id=?", (identity,)
            ).fetchone()
        if row is None:
            return None
        if row["request_hash"] not in hashes:
            raise ReviewConflict("request_id already belongs to different content")
        return json.loads(row["response"])

    @staticmethod
    def _object(db, kind, identity, version=None):
        if version is None:
            row = db.execute(
                "SELECT version,body FROM objects WHERE kind=? AND id=? ORDER BY version DESC LIMIT 1",
                (kind, identity),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT version,body FROM objects WHERE kind=? AND id=? AND version=?",
                (kind, identity, version),
            ).fetchone()
        if row is None:
            raise FileNotFoundError(f"{kind} revision is unavailable")
        body = json.loads(row["body"])
        return {
            "id": identity,
            "version": row["version"],
            "sha256": contracts.digest(body),
            "content": body,
        }

    @staticmethod
    def _save_object(db, kind, identity, expected_version, content):
        contracts.text(identity, "object id")
        if type(expected_version) is not int or expected_version < 0:
            raise ValueError("expected_version must be a nonnegative integer")
        row = db.execute(
            "SELECT MAX(version) FROM objects WHERE kind=? AND id=?", (kind, identity)
        ).fetchone()
        previous = row[0] or 0
        if previous != expected_version:
            raise ReviewConflict(f"{kind} version changed; reload before editing")
        encoded = contracts.canonical(content)
        if len(encoded.encode()) > MAX_CONTENT_BYTES:
            raise ValueError("object content exceeds size limit")
        db.execute(
            "INSERT INTO objects VALUES (?,?,?,?)",
            (kind, identity, previous + 1, encoded),
        )
        return {
            "id": identity,
            "version": previous + 1,
            "sha256": contracts.digest(content),
            "content": content,
        }

    def objects(self, kind):
        with self._read() as db:
            return [
                self._object(db, kind, row["id"])
                for row in db.execute(
                    "SELECT DISTINCT id FROM objects WHERE kind=? ORDER BY id", (kind,)
                )
            ]

    def object_history(self, kind, identity):
        with self._read() as db:
            return [
                self._object(db, kind, identity, row["version"])
                for row in db.execute(
                    "SELECT version FROM objects WHERE kind=? AND id=? ORDER BY version",
                    (kind, identity),
                )
            ]

    def operation_history(self, *, after=0, limit=100):
        if (
            type(after) is not int
            or after < 0
            or type(limit) is not int
            or not 1 <= limit <= 1000
        ):
            raise ValueError("invalid history cursor or limit")
        with self._read() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM events WHERE sequence>? ORDER BY sequence LIMIT ?",
                    (after, limit),
                )
            ]
        return {"items": rows, "cursor": rows[-1]["sequence"] if rows else after}
