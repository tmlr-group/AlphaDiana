"""Transactional local review authority, drafts, immutable cases and receipts.

A SQLite transaction accepts a review and updates its queue projection together.
Frozen case content includes private scoring bindings; public methods project
only admitted inputs. No operation writes source runs or official scores.
"""

from __future__ import annotations

import base64
import csv
import io
import json
from datetime import datetime, timezone
from uuid import uuid4

from alphacore.storage import read_bytes

from alphadiana.results.review import contracts
from alphadiana.results.review.anchors import validate_anchor
from alphadiana.results.review.evidence import (
    ReviewConflict,
    observations,
    public_record,
    resolve,
    resolve_sources,
)
from alphadiana.results.review.storage import MAX_CONTENT_BYTES, WorkspaceStore


def _now():
    return datetime.now(timezone.utc).isoformat()


def _public_case(case):
    from alphadiana.results.review.origin import public_origin

    result = {
        k: case[k]
        for k in (
            "id",
            "version",
            "name",
            "problem",
            "scorer_name",
            "source",
            "review_id",
            "archived",
            "attachments",
        )
    }
    origin = public_origin(case)
    return {**result, **({"task_origin": origin} if origin is not None else {})}


class ReviewWorkspace(WorkspaceStore):
    """One native review/case store scoped to an authorized results directory."""

    def observe(self, **query):
        return observations(self.root, mask=self.mask, **query)

    def inspect(self, source):
        return public_record(
            source, resolve(self.root, source), detail=True, mask=self.mask
        )

    def inspect_summary(self, *, source):
        result = self.inspect(source)
        remaining, clipped = 65536, False

        def bounded(value):
            nonlocal remaining, clipped
            if isinstance(value, str):
                raw = value.encode()
                part = raw[:remaining]
                remaining -= len(part)
                clipped |= len(part) < len(raw)
                return part.decode(errors="ignore")
            if isinstance(value, list):
                clipped |= len(value) > 100
                return [bounded(item) for item in value[:100]]
            if isinstance(value, dict):
                return {key: bounded(item) for key, item in value.items()}
            return value

        for key in ("problem", "raw_output", "predicted", "request_messages", "trajectory"):
            result[key] = bounded(result.get(key))
        result["payload_coverage"] = "partial; read full public payload by source path" if clipped else "complete"
        return result

    def put_rubric(self, *, definition, request_id):
        contracts.rubric(definition)
        identity = contracts.digest(definition)

        def action(db):
            db.execute(
                "INSERT OR IGNORE INTO rubrics VALUES (?, ?)",
                (identity, contracts.canonical(definition)),
            )
            return {"id": identity, **definition}

        return self._write(
            request_id, {"operation": "rubric", "definition": definition}, action
        )

    def list_rubrics(self):
        with self._read() as db:
            return [
                {"id": row["id"], **json.loads(row["body"])}
                for row in db.execute("SELECT * FROM rubrics ORDER BY rowid")
            ]

    @staticmethod
    def _get(db, table, identity):
        # Table names are internal literals; caller input is always bound.
        if table not in {"rubrics", "queues", "reviews", "freezes"}:
            raise ValueError("invalid workspace object type")
        row = db.execute(f"SELECT body FROM {table} WHERE id=?", (identity,)).fetchone()
        if row is None:
            raise FileNotFoundError(f"{table} object does not exist")
        return json.loads(row["body"])

    def create_queue(self, *, name, rubric_id, sources, request_id):
        contracts.text(name, "queue name")
        if not isinstance(sources, list) or not 1 <= len(sources) <= 10000:
            raise ValueError("queue requires 1–10000 sources")
        if len({contracts.digest(ref) for ref in sources}) != len(sources):
            raise ValueError("queue sources must be unique")
        payload = {
            "operation": "queue",
            "name": name,
            "rubric_id": rubric_id,
            "sources": sources,
        }

        def action(db):
            self._get(db, "rubrics", rubric_id)
            snapshots = resolve_sources(self.root, sources, max_bytes=MAX_CONTENT_BYTES)
            queue = {
                "id": uuid4().hex,
                "name": name,
                "rubric_id": rubric_id,
                "created_at": _now(),
            }
            db.execute(
                "INSERT INTO queues VALUES (?, ?)",
                (queue["id"], contracts.canonical(queue)),
            )
            db.executemany(
                "INSERT INTO items (queue_id, position, source, snapshot) VALUES (?, ?, ?, ?)",
                [
                    (
                        queue["id"],
                        i,
                        contracts.canonical(ref),
                        contracts.canonical(record),
                    )
                    for i, (ref, record) in enumerate(zip(sources, snapshots))
                ],
            )
            return queue

        return self._write(request_id, payload, action)

    def list_queues(self):
        with self._read() as db:
            result = []
            for row in db.execute("SELECT body FROM queues ORDER BY rowid"):
                queue = json.loads(row["body"])
                counts = db.execute(
                    "SELECT COUNT(*), COUNT(accepted_id) FROM items WHERE queue_id=?",
                    (queue["id"],),
                ).fetchone()
                result.append({**queue, "total": counts[0], "completed": counts[1]})
            return result

    @staticmethod
    def _item(db, queue_id, position):
        if type(position) is not int or position < 0:
            raise ValueError("position must be a nonnegative integer")
        row = db.execute(
            "SELECT * FROM items WHERE queue_id=? AND position=?", (queue_id, position)
        ).fetchone()
        if row is None:
            raise FileNotFoundError("queue item does not exist")
        return row

    def queue_item(self, *, queue_id, position):
        with self._read() as db:
            queue = self._get(db, "queues", queue_id)
            item = self._item(db, queue_id, position)
            source = json.loads(item["source"])
            snapshot = json.loads(item["snapshot"])
            try:
                resolve(self.root, source)
                state = "current"
            except (FileNotFoundError, ReviewConflict):
                state = "stale"
            return {
                "queue": queue,
                "position": position,
                "revision": item["revision"],
                "source_state": state,
                "evidence": public_record(
                    source, snapshot, detail=True, mask=self.mask
                ),
                "rubric": self._get(db, "rubrics", queue["rubric_id"]),
                "draft": json.loads(item["draft"]) if item["draft"] else None,
                "accepted": self._get(db, "reviews", item["accepted_id"])
                if item["accepted_id"]
                else None,
            }

    def save_review(
        self, *, queue_id, position, expected_revision, review, complete, request_id
    ):
        if (
            type(expected_revision) is not int
            or expected_revision < 0
            or type(complete) is not bool
        ):
            raise ValueError("review requires an integer revision and boolean complete")
        payload = {
            "operation": "review",
            "queue_id": queue_id,
            "position": position,
            "expected_revision": expected_revision,
            "review": review,
            "complete": complete,
        }

        def action(db):
            queue = self._get(db, "queues", queue_id)
            item = self._item(db, queue_id, position)
            if item["revision"] != expected_revision:
                raise ReviewConflict("Review revision changed; reload before saving")
            source = json.loads(item["source"])
            record = resolve(self.root, source)
            self._validate_review(
                review,
                self._get(db, "rubrics", queue["rubric_id"]),
                record,
                complete,
                mask=self.mask,
            )
            revision = expected_revision + 1
            accepted = item["accepted_id"]
            if complete:
                accepted = uuid4().hex
                body = {
                    "id": accepted,
                    "queue_id": queue_id,
                    "position": position,
                    "revision": revision,
                    "source": source,
                    "rubric_id": queue["rubric_id"],
                    "review": review,
                    "previous": item["accepted_id"],
                    "accepted_at": _now(),
                }
                db.execute(
                    "INSERT INTO reviews VALUES (?, ?)",
                    (accepted, contracts.canonical(body)),
                )
            db.execute(
                "UPDATE items SET revision=?, draft=?, accepted_id=? WHERE queue_id=? AND position=?",
                (
                    revision,
                    None if complete else contracts.canonical(review),
                    accepted,
                    queue_id,
                    position,
                ),
            )
            return {
                "revision": revision,
                "accepted_id": accepted,
                "state": "accepted" if complete else "draft",
            }

        return self._write(request_id, payload, action)

    @staticmethod
    def _validate_review(review, definition, record, complete, mask=None):
        if not isinstance(review, dict) or set(review) != {
            "reviewer",
            "authority",
            "values",
            "comment",
            "anchor",
            "correction",
        }:
            raise ValueError(
                "review requires reviewer, authority, values, comment, anchor and correction"
            )
        contracts.text(review["reviewer"], "local reviewer label")
        if review["authority"] not in {"human", "judge", "custom"}:
            raise ValueError("review authority must be human, judge or custom")
        if complete:
            contracts.assessment(review["values"], definition)
        else:
            if not isinstance(review["values"], dict):
                raise ValueError("draft values must be a mapping")
            unknown = set(review["values"]) - {
                d["name"] for d in definition["dimensions"]
            }
            if unknown:
                raise ValueError("draft has unknown rubric dimensions")
            filled = {
                d["name"]: review["values"].get(d["name"], {"state": "missing"})
                for d in definition["dimensions"]
            }
            contracts.assessment(filled, definition)
        if not isinstance(review["comment"], str) or (
            review["correction"] is not None
            and not isinstance(review["correction"], str)
        ):
            raise ValueError("comment and correction must be text")
        validate_anchor(review["anchor"], record, mask=mask)

    def _attachments(self, record):
        attachments = {}
        # Only source-local input attachments are admitted, never artifact_origin.
        artifact_root = self.root / record["_review_run"] / "artifacts"
        for name, ref in record.get("task_attachments", {}).items():
            data = read_bytes(artifact_root, ref["path"], limit=MAX_CONTENT_BYTES)
            import hashlib

            if hashlib.sha256(data).hexdigest() != ref["sha256"]:
                raise ReviewConflict("Task attachment changed")
            attachments[name] = base64.b64encode(data).decode()
        return attachments

    def create_case(
        self,
        *,
        name,
        source=None,
        review_id=None,
        manual=None,
        expected_version=0,
        case_id=None,
        archived=False,
        scorer_config=None,
        request_id,
    ):
        contracts.text(name, "case name")
        if (
            type(expected_version) is not int
            or expected_version < 0
            or type(archived) is not bool
        ):
            raise ValueError("invalid case revision or archive state")
        if (manual is None) == (source is None):
            raise ValueError("provide exactly one manual task or source")
        payload = {
            "operation": "case",
            "name": name,
            "source": source,
            "review_id": review_id,
            "manual": manual,
            "expected_version": expected_version,
            "case_id": case_id,
            "archived": archived,
            "scorer_config": scorer_config,
        }

        def action(db):
            identity = case_id or uuid4().hex
            previous = (
                db.execute(
                    "SELECT MAX(version) FROM cases WHERE id=?", (identity,)
                ).fetchone()[0]
                or 0
            )
            if previous != expected_version:
                raise ReviewConflict("Case version changed; reload before editing")
            if source is not None:
                record = resolve(self.root, source)
                from alphadiana.results.review.origin import saved_task_origin

                origin = saved_task_origin(self.root, source, record, db=db)
                retained_scorer_config = (origin.get("scorer") or {}).get("config")
                if (
                    scorer_config is not None
                    and retained_scorer_config is not None
                    and scorer_config != retained_scorer_config
                ):
                    raise ReviewConflict(
                        "Declared scorer_config conflicts with the frozen source contract"
                    )
                if (
                    scorer_config is not None
                    and "scorer_config" in record
                    and scorer_config != record["scorer_config"]
                ):
                    raise ReviewConflict(
                        "Declared scorer_config conflicts with the retained source settings"
                    )
                if review_id is not None:
                    accepted = self._get(db, "reviews", review_id)
                    if accepted["source"] != source:
                        raise ReviewConflict("Review belongs to a different source")
                task = {
                    "problem": record.get("problem"),
                    "ground_truth": record.get("ground_truth"),
                    "task_metadata": record.get("task_metadata", {}),
                    "scorer_name": record.get("scorer_name"),
                    "scorer_config": record.get(
                        "scorer_config",
                        retained_scorer_config
                        if retained_scorer_config is not None
                        else scorer_config,
                    ),
                    "task_origin": origin,
                    "attachments": self._attachments(
                        {**record, "_review_run": source["run_id"]}
                    ),
                }
            else:
                task = self._validate_manual(manual)
            contracts.text(task["problem"], "case problem")
            contracts.text(task["scorer_name"], "case scorer_name")
            if task.get("scorer_config") is None:
                raise ValueError(
                    "Source lacks scorer settings; provide scorer_config for this new case"
                )
            if not isinstance(task.get("scorer_config"), dict):
                raise TypeError("scorer_config must be a mapping")
            case = {
                "id": identity,
                "version": previous + 1,
                "name": name,
                "source": source,
                "review_id": review_id,
                "archived": archived,
                **task,
            }
            encoded = contracts.canonical(case)
            if len(encoded.encode()) > MAX_CONTENT_BYTES:
                raise ValueError("case exceeds size limit")
            db.execute(
                "INSERT INTO cases VALUES (?, ?, ?)",
                (identity, case["version"], encoded),
            )
            return {**_public_case(case), "name": name}

        return self._write(request_id, payload, action)

    @staticmethod
    def _validate_manual(manual):
        if isinstance(manual, dict):
            manual = {"scorer_config": {}, **manual}
        if not isinstance(manual, dict) or set(manual) != {
            "problem",
            "ground_truth",
            "scorer_name",
            "attachments",
            "scorer_config",
        }:
            raise ValueError(
                "manual task requires problem, ground_truth, scorer_name and attachments"
            )
        contracts.text(manual["problem"], "problem")
        contracts.text(manual["scorer_name"], "scorer_name")
        if not isinstance(manual["scorer_config"], dict):
            raise TypeError("scorer_config must be a mapping")
        if not isinstance(manual["attachments"], dict):
            raise TypeError("attachments must be a name/base64 mapping")
        for name, content in manual["attachments"].items():
            contracts.text(name, "attachment name")
            if not isinstance(content, str):
                raise TypeError("attachment content must be base64 text")
            try:
                base64.b64decode(content, validate=True)
            except ValueError as exc:
                raise ValueError("invalid base64 attachment") from exc
        return {**manual, "task_metadata": {}}

    def list_cases(self):
        with self._read() as db:
            rows = db.execute(
                "SELECT c.body FROM cases c JOIN (SELECT id, MAX(version) v FROM cases GROUP BY id) latest ON c.id=latest.id AND c.version=latest.v ORDER BY c.rowid"
            )
            return [
                {**_public_case(case), "name": case["name"]}
                for row in rows
                if (case := json.loads(row["body"]))
            ]

    def revise_case(
        self, *, case_id, expected_version, name, problem, archived, request_id
    ):
        contracts.text(case_id, "case_id")
        contracts.text(name, "case name")
        contracts.text(problem, "case problem")
        if (
            type(expected_version) is not int
            or expected_version < 1
            or type(archived) is not bool
        ):
            raise ValueError("invalid case version or archive state")
        payload = {
            "operation": "revise_case",
            "case_id": case_id,
            "expected_version": expected_version,
            "name": name,
            "problem": problem,
            "archived": archived,
        }

        def action(db):
            latest = db.execute(
                "SELECT version, body FROM cases WHERE id=? ORDER BY version DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            if latest is None:
                raise FileNotFoundError("case does not exist")
            if latest["version"] != expected_version:
                raise ReviewConflict("Case version changed; reload before editing")
            body = json.loads(latest["body"])
            body.update(
                name=name,
                problem=problem,
                archived=archived,
                version=expected_version + 1,
            )
            db.execute(
                "INSERT INTO cases VALUES (?, ?, ?)",
                (case_id, body["version"], contracts.canonical(body)),
            )
            return _public_case(body)

        return self._write(request_id, payload, action)

    def case_history(self, *, case_id):
        with self._read() as db:
            return [
                _public_case(json.loads(row["body"]))
                for row in db.execute(
                    "SELECT body FROM cases WHERE id=? ORDER BY version", (case_id,)
                )
            ]

    def import_cases(self, *, content, format, request_id):
        if not isinstance(content, str) or len(content.encode()) > MAX_CONTENT_BYTES:
            raise ValueError("import content exceeds size limit")
        if format == "json":
            tasks = json.loads(content)
        elif format == "csv":
            tasks = []
            reader = csv.DictReader(io.StringIO(content))
            if reader.fieldnames != ["name", "problem", "ground_truth", "scorer_name"]:
                raise ValueError(
                    "CSV columns must be name,problem,ground_truth,scorer_name"
                )
            for row in reader:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("incomplete CSV row")
                tasks.append({**row, "attachments": {}})
        else:
            raise ValueError("import format must be json or csv")
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 10000:
            raise ValueError("import requires 1–10000 tasks")
        validated = []
        for task in tasks:
            if not isinstance(task, dict) or "name" not in task:
                raise ValueError("import task requires name")
            contracts.text(task["name"], "case name")
            validated.append(
                {
                    "name": task["name"],
                    **self._validate_manual(
                        {k: v for k, v in task.items() if k != "name"}
                    ),
                }
            )

        def action(db):
            result = []
            for task in validated:
                case = {
                    "id": uuid4().hex,
                    "version": 1,
                    "source": None,
                    "review_id": None,
                    "archived": False,
                    **task,
                }
                db.execute(
                    "INSERT INTO cases VALUES (?, ?, ?)",
                    (case["id"], 1, contracts.canonical(case)),
                )
                result.append({**_public_case(case), "name": case["name"]})
            return {"cases": result}

        return self._write(
            request_id,
            {"operation": "import", "content": content, "format": format},
            action,
        )

    def freeze(self, *, name, members, request_id):
        contracts.text(name, "frozen dataset name")
        if not isinstance(members, list) or not 1 <= len(members) <= 10000:
            raise ValueError("freeze requires 1–10000 ordered members")
        if any(
            not isinstance(m, dict)
            or set(m) != {"id", "version"}
            or type(m["version"]) is not int
            for m in members
        ):
            raise ValueError("members require exact case id/version")
        if len({m["id"] for m in members}) != len(members):
            raise ValueError("freeze cannot repeat a case")

        def action(db):
            cases = []
            for member in members:
                row = db.execute(
                    "SELECT body FROM cases WHERE id=? AND version=?",
                    (member["id"], member["version"]),
                ).fetchone()
                if row is None:
                    raise FileNotFoundError("case version does not exist")
                case = json.loads(row["body"])
                if case["archived"]:
                    raise ValueError("cannot freeze archived case version")
                cases.append(case)
            scorers = {
                contracts.digest(
                    {"name": c["scorer_name"], "config": c["scorer_config"]}
                )
                for c in cases
            }
            if len(scorers) != 1:
                raise ValueError(
                    "freeze requires one scorer; create separate datasets for different scoring contracts"
                )
            reviews = {
                case["review_id"]: self._get(db, "reviews", case["review_id"])
                for case in cases
                if case["review_id"] is not None
            }
            rubrics = {
                review["rubric_id"]: self._get(db, "rubrics", review["rubric_id"])
                for review in reviews.values()
            }
            body = {
                "schema": "diana.review-cases.v1",
                "name": name,
                "cases": cases,
                "reviews": reviews,
                "rubrics": rubrics,
            }
            if len(contracts.canonical(body).encode()) > MAX_CONTENT_BYTES:
                raise ValueError("frozen dataset exceeds size limit")
            identity = contracts.digest(body)
            db.execute(
                "INSERT OR IGNORE INTO freezes VALUES (?, ?)",
                (identity, contracts.canonical(body)),
            )
            return self._public_freeze(identity, body)

        return self._write(
            request_id,
            {"operation": "freeze", "name": name, "members": members},
            action,
        )

    @staticmethod
    def _public_freeze(identity, body):
        return {
            "id": identity,
            "schema": body["schema"],
            "name": body["name"],
            "cases": [_public_case(case) for case in body["cases"]],
        }

    def list_freezes(self):
        with self._read() as db:
            return [
                self._public_freeze(row["id"], json.loads(row["body"]))
                for row in db.execute("SELECT * FROM freezes ORDER BY rowid")
            ]

    def frozen(self, identity, *, scoring=False):
        with self._read() as db:
            body = self._get(db, "freezes", identity)
        if contracts.digest(body) != identity:
            raise ReviewConflict("Frozen dataset content changed")
        return body if scoring else self._public_freeze(identity, body)

    def restore_frozen(self, *, bundle, request_id):
        if not isinstance(bundle, dict) or set(bundle) != {"id", "content"}:
            raise ValueError("private bundle requires id and content")
        content = bundle["content"]
        if (
            not isinstance(content, dict)
            or set(content) != {"schema", "name", "cases", "reviews", "rubrics"}
            or content["schema"] != "diana.review-cases.v1"
        ):
            raise ValueError("unsupported frozen bundle schema")
        if contracts.digest(content) != bundle["id"]:
            raise ReviewConflict("Frozen bundle digest does not match")
        if not isinstance(content["cases"], list) or not content["cases"]:
            raise ValueError("frozen bundle has no cases")
        for case in content["cases"]:
            self._validate_manual(
                {
                    k: case[k]
                    for k in (
                        "problem",
                        "ground_truth",
                        "scorer_name",
                        "scorer_config",
                        "attachments",
                    )
                }
            )
            if case["review_id"] is not None:
                accepted = content["reviews"][case["review_id"]]
                definition = content["rubrics"][accepted["rubric_id"]]
                contracts.rubric(definition)
                if contracts.digest(definition) != accepted["rubric_id"]:
                    raise ReviewConflict("Frozen rubric digest changed")
                contracts.assessment(accepted["review"]["values"], definition)

        def action(db):
            db.execute(
                "INSERT OR IGNORE INTO freezes VALUES (?, ?)",
                (bundle["id"], contracts.canonical(content)),
            )
            return self._public_freeze(bundle["id"], content)

        return self._write(
            request_id, {"operation": "restore", "bundle": bundle}, action
        )
