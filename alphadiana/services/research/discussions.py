"""Source-bound review discussions with Core identity and canonical receipts."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from alphacore.access import Principal

from alphadiana.results.review import contracts
from alphadiana.results.review.anchors import validate_anchor
from alphadiana.results.review.evidence import ReviewConflict, public_record, resolve
from alphadiana.results.review.storage import WorkspaceStore


class Discussions(WorkspaceStore):
    def __init__(self, results_dir, *, actor=None, mask=None, people=None):
        super().__init__(results_dir, actor=actor, mask=mask)
        self.people = people or (
            lambda: [
                {"subject": "local", "username": "Local operator", "role": "admin"}
            ]
        )

    def _public(self, value):
        from alphadiana.results.store import _redact_for_persistence

        projected = self.mask(_redact_for_persistence(value))
        return {
            **projected,
            "projection": {
                "policy": "diana.persistence-mask.v1",
                "masked": projected != value,
            },
        }

    def queue_assignment(self, *, queue_id):
        with self._read() as db:
            if (
                db.execute("SELECT 1 FROM queues WHERE id=?", (queue_id,)).fetchone()
                is None
            ):
                raise FileNotFoundError("review queue is unavailable")
            row = db.execute(
                "SELECT version,body FROM objects WHERE kind='queue_assignment' AND id=? ORDER BY version DESC LIMIT 1",
                (queue_id,),
            ).fetchone()
        return {
            "id": queue_id,
            "version": row["version"] if row else 0,
            "assignee": json.loads(row["body"])["assignee"] if row else None,
        }

    def assign_queue(self, *, queue_id, assignee, expected_version, request_id):
        person = self._person(assignee, assigned=True)

        def action(db):
            if (
                db.execute("SELECT 1 FROM queues WHERE id=?", (queue_id,)).fetchone()
                is None
            ):
                raise FileNotFoundError("review queue is unavailable")
            revision = self._save_object(
                db,
                "queue_assignment",
                queue_id,
                expected_version,
                {"assignee": person, "assigned_by": self._author()},
            )
            return {"id": queue_id, "version": revision["version"], "assignee": person}

        return self._write(
            request_id,
            {
                "operation": "assign_review_queue",
                "queue_id": queue_id,
                "assignee": assignee,
                "expected_version": expected_version,
            },
            action,
        )

    def _author(self):
        actor = self.actor or Principal.local()
        return {
            "subject": actor.subject,
            "label": actor.label,
            "profile": actor.profile,
        }

    def _person(self, identity, *, assigned=False):
        if identity is None:
            return None
        matches = [person for person in self.people() if person["subject"] == identity]
        if not matches or (
            assigned and matches[0]["role"] not in {"reviewer", "editor", "admin"}
        ):
            raise ValueError("person is not an eligible member of this workspace")
        return {"subject": matches[0]["subject"], "label": matches[0]["username"]}

    def threads(self, *, source):
        return [
            self._public(thread)
            for thread in self.objects("review_thread")
            if thread["content"]["source"] == source
        ]

    def create_thread(self, *, source, title, assignee=None, request_id):
        contracts.text(title, "discussion title")
        if len(title) > 200:
            raise ValueError("discussion title exceeds 200 characters")
        assigned = self._person(assignee, assigned=True)
        if (
            assigned is not None
            and self.actor is not None
            and assignee != self.actor.subject
        ):
            self.actor.require("edit")

        def action(db):
            record = resolve(self.root, source)
            body = {
                "source": source,
                "title": title,
                "status": "open",
                "assignee": assigned,
                "author": self._author(),
                "snapshot": public_record(source, record, detail=True, mask=self.mask),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            return self._public(
                self._save_object(db, "review_thread", uuid4().hex, 0, body)
            )

        return self._write(
            request_id,
            {
                "operation": "create_discussion",
                "source": source,
                "title": title,
                "assignee": assignee,
            },
            action,
        )

    def discussion(self, *, thread_id):
        with self._read() as db:
            thread = self._object(db, "review_thread", thread_id)
        comments = [
            comment
            for comment in self.objects("review_comment")
            if comment["content"]["thread_id"] == thread_id
        ]
        comments.sort(key=lambda comment: comment["content"]["created_at"])
        reactions = [
            reaction
            for reaction in self.objects("review_reaction")
            if reaction["content"]["thread_id"] == thread_id
        ]
        return {
            "thread": self._public(thread),
            "comments": [self._public(comment) for comment in comments],
            "reactions": reactions,
        }

    def reply(
        self, *, thread_id, body, parent_id=None, mentions=None, anchor=None, request_id
    ):
        contracts.text(body, "comment")
        if len(body) > 8000:
            raise ValueError("comment exceeds 8000 characters")
        mentions = [] if mentions is None else mentions
        if (
            not isinstance(mentions, list)
            or len(mentions) > 20
            or len(set(mentions)) != len(mentions)
        ):
            raise ValueError(
                "comment mentions require at most 20 unique workspace subjects"
            )
        recipients = [self._person(subject) for subject in mentions]

        def action(db):
            thread = self._object(db, "review_thread", thread_id)["content"]
            if thread["status"] != "open":
                raise ReviewConflict("discussion is resolved")
            if (
                parent_id is not None
                and self._object(db, "review_comment", parent_id)["content"][
                    "thread_id"
                ]
                != thread_id
            ):
                raise ValueError("reply belongs to another source discussion")
            record = resolve(self.root, thread["source"])
            validate_anchor(anchor, record, mask=self.mask)
            count = db.execute(
                "SELECT COUNT(*) FROM objects WHERE kind='review_comment' AND json_extract(body,'$.thread_id')=?",
                (thread_id,),
            ).fetchone()[0]
            if count >= 200:
                raise ValueError("discussion reached the 200-comment profile limit")
            identity = uuid4().hex
            content = {
                "thread_id": thread_id,
                "body": body,
                "parent_id": parent_id,
                "mentions": recipients,
                "anchor": anchor,
                "author": self._author(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            revision = self._save_object(db, "review_comment", identity, 0, content)
            for person in recipients:
                notice_id = contracts.digest(["mention", identity, person["subject"]])
                notice = {
                    "id": notice_id,
                    "kind": "inbox",
                    "destination": None,
                    "recipient": person["subject"],
                    "event": {
                        "event_type": "review_mention",
                        "thread_id": thread_id,
                        "comment_id": identity,
                        "source_ids": [thread["source"]],
                    },
                    "attempts": 0,
                }
                db.execute(
                    "INSERT INTO deliveries VALUES (?,?,'pending')",
                    (notice_id, contracts.canonical(notice)),
                )
            return self._public(revision)

        return self._write(
            request_id,
            {
                "operation": "discussion_reply",
                "thread_id": thread_id,
                "body": body,
                "parent_id": parent_id,
                "mentions": mentions,
                "anchor": anchor,
            },
            action,
        )

    def update_thread(
        self, *, thread_id, expected_version, status, assignee, request_id
    ):
        if status not in {"open", "resolved"}:
            raise ValueError("invalid discussion status")
        assigned = self._person(assignee, assigned=True)

        def action(db):
            current = self._object(db, "review_thread", thread_id)
            content = current["content"]
            actor = self.actor or Principal.local()
            if content["assignee"] != assigned:
                actor.require("edit")
            owners = {
                content["author"]["subject"],
                (content.get("assignee") or {}).get("subject"),
            }
            if content["status"] != status and actor.subject not in owners:
                actor.require("manage")
            return self._public(
                self._save_object(
                    db,
                    "review_thread",
                    thread_id,
                    expected_version,
                    {**content, "status": status, "assignee": assigned},
                )
            )

        return self._write(
            request_id,
            {
                "operation": "update_discussion",
                "thread_id": thread_id,
                "expected_version": expected_version,
                "status": status,
                "assignee": assignee,
            },
            action,
        )

    def react(
        self, *, thread_id, comment_id, emoji, active, expected_version, request_id
    ):
        if emoji not in {"👍", "👀", "✅"} or type(active) is not bool:
            raise ValueError("invalid supported reaction")
        author = self._author()
        identity = contracts.digest([comment_id, author["subject"], emoji])

        def action(db):
            comment = self._object(db, "review_comment", comment_id)
            if comment["content"]["thread_id"] != thread_id:
                raise ValueError("reaction belongs to another discussion")
            content = {
                "thread_id": thread_id,
                "comment_id": comment_id,
                "emoji": emoji,
                "active": active,
                "author": author,
            }
            return self._save_object(
                db, "review_reaction", identity, expected_version, content
            )

        return self._write(
            request_id,
            {
                "operation": "discussion_reaction",
                "thread_id": thread_id,
                "comment_id": comment_id,
                "emoji": emoji,
                "active": active,
                "expected_version": expected_version,
            },
            action,
        )
