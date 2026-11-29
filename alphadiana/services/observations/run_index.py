"""Receipt-backed, rebuildable public observations from committed native JSONL.

The source remains authoritative. Index pages and their checkpoint share the
workspace transaction and are never benchmark completion or scoring receipts.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math

from alphacore.storage import read_bytes

from alphadiana.results.paths import relative_result_path, require_active_run
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import (
    SOURCE_LIMIT,
    ReviewConflict,
    public_record,
)
from alphadiana.results.review.storage import WorkspaceStore

SEARCH_BYTES = 64 * 1024
BATCH_BYTES = 4 * 1024 * 1024
FIELDS = {
    "task_id",
    "sample_index",
    "attempt_id",
    "agent",
    "timestamp",
    "score",
    "correct",
    "score_status",
}


def _sha(content):
    return hashlib.sha256(content).hexdigest()


def query_contract(search, filters, sort, descending):
    if not isinstance(search, str) or len(search) > 1000:
        raise ValueError("Index search requires at most 1000 characters")
    if not isinstance(filters, list) or len(filters) > 8:
        raise ValueError("Index query supports at most eight typed filters")
    if sort not in {"line", *FIELDS} or type(descending) is not bool:
        raise ValueError("Unsupported index sort")
    for item in filters:
        if not isinstance(item, dict) or set(item) != {"field", "op", "value"}:
            raise ValueError("Index filter requires field, op and value")
        field, op, value = item["field"], item["op"], item["value"]
        if field not in FIELDS or op not in {
            "eq",
            "ne",
            "contains",
            "lt",
            "lte",
            "gt",
            "gte",
        }:
            raise ValueError("Unsupported index field/operator")
        if field in {"score", "sample_index"}:
            if (
                type(value) not in {int, float}
                or not math.isfinite(value)
                or op == "contains"
            ):
                raise ValueError("Numeric index filters require a numeric value")
        elif field == "correct":
            if type(value) is not bool or op not in {"eq", "ne"}:
                raise ValueError("Correctness filters require a boolean equality")
        elif value is not None and not isinstance(value, str):
            raise ValueError("Text index filters require text or null")
        elif op not in {"eq", "ne", "contains"} or (op == "contains" and value is None):
            raise ValueError("Text index filters support equality or contains")
    return {
        "search": search,
        "filters": filters,
        "sort": sort,
        "descending": descending,
    }


def _field(item, field):
    if field == "line":
        return item["source"]["line"]
    if field in {"score", "correct", "score_status"}:
        return item["official_score"].get(field)
    return item.get(field)


def _matches(item, rule):
    value, target, op = _field(item, rule["field"]), rule["value"], rule["op"]
    if value is not None and (
        (rule["field"] in {"score", "sample_index"} and type(value) not in {int, float})
        or (rule["field"] == "correct" and type(value) is not bool)
    ):
        return False
    if op == "eq":
        return value == target
    if op == "ne":
        return value != target
    if value is None:
        return False
    if op == "contains":
        return isinstance(value, str) and target.casefold() in value.casefold()
    if type(value) not in {int, float}:
        return False
    return {
        "lt": value < target,
        "lte": value <= target,
        "gt": value > target,
        "gte": value >= target,
    }[op]


class ObservationIndex(WorkspaceStore):
    @staticmethod
    def retention_objects(db, run_ids):
        slots = ",".join("?" for _ in run_ids)
        rows = db.execute(
            f"SELECT kind,id,version,body FROM objects WHERE "
            f"(kind='observation_index' AND id IN ({slots})) OR "
            f"(kind='observation_page' AND json_extract(body,'$.run_id') IN ({slots})) "
            "ORDER BY kind,id,version",
            (*run_ids, *run_ids),
        )
        return [
            {
                "kind": row["kind"],
                "id": row["id"],
                "version": row["version"],
                "sha256": _sha(row["body"].encode()),
            }
            for row in rows
        ]

    def views(self):
        return self.objects("observation_view")

    def save_view(self, *, view_id, expected_version, name, run_id, query, request_id):
        contracts.text(name, "view name")
        relative_result_path(run_id, label="run_id")
        if not isinstance(query, dict) or set(query) - {
            "search",
            "filters",
            "sort",
            "descending",
        }:
            raise ValueError("Saved view requires a typed index query")
        spec = query_contract(
            query.get("search", ""),
            query.get("filters", []),
            query.get("sort", "line"),
            query.get("descending", False),
        )
        body = {"name": name, "run_id": run_id, "query": spec}
        return self._write(
            request_id,
            {
                "operation": "index.view_save",
                "view_id": view_id,
                "expected_version": expected_version,
                **body,
            },
            lambda db: self._save_object(
                db, "observation_view", view_id, expected_version, body
            ),
        )

    def _source(self, run_id):
        relative_result_path(run_id, label="run_id")
        require_active_run(self.root, run_id)
        return read_bytes(self.root, run_id + ".jsonl", limit=SOURCE_LIMIT)

    def _current(self, db, run_id):
        try:
            return self._object(db, "observation_index", run_id)
        except FileNotFoundError:
            return {
                "version": 0,
                "content": {
                    "generation": 0,
                    "offset": 0,
                    "line": 0,
                    "pages": [],
                    "prefix_sha256": _sha(b""),
                },
            }

    def status(self, *, run_id):
        content = self._source(run_id)
        with self._read() as db:
            revision = self._current(db, run_id)
        state = revision["content"]
        offset = state["offset"]
        changed = (
            len(content) < offset or _sha(content[:offset]) != state["prefix_sha256"]
        )
        complete = content.rfind(b"\n") + 1
        return {
            "run_id": run_id,
            "version": revision["version"],
            "generation": state["generation"],
            "indexed_bytes": offset,
            "source_bytes": len(content),
            "pending_tail_bytes": len(content) - complete,
            "lag_bytes": max(0, complete - offset),
            "indexed_rows": state.get("count", 0),
            "state": "source_changed"
            if changed
            else "not_indexed"
            if not revision["version"]
            else "lagging"
            if complete > offset
            else "pending_tail"
            if complete < len(content)
            else "caught_up",
            "job_completion": "independent",
            "search_bytes_per_row": SEARCH_BYTES,
        }

    def step(
        self, *, run_id, expected_version, request_id, rebuild=False, batch_size=100
    ):
        if (
            type(rebuild) is not bool
            or type(batch_size) is not int
            or not 1 <= batch_size <= 100
        ):
            raise ValueError(
                "Index batches require 1–100 rows and an explicit rebuild flag"
            )
        if type(expected_version) is not int or expected_version < 0:
            raise ValueError("Index update requires its current version")
        payload = {
            "operation": "index.step",
            "run_id": run_id,
            "expected_version": expected_version,
            "rebuild": rebuild,
            "batch_size": batch_size,
        }
        content = self._source(run_id)
        receipt = self.retained_receipt(request_id, payload)
        if receipt is not None:
            return receipt

        def action(db):
            require_active_run(self.root, run_id)
            previous = self._current(db, run_id)
            if previous["version"] != expected_version:
                raise ReviewConflict("Index changed; read its current status")
            state = previous["content"]
            changed = _sha(content[: state["offset"]]) != state["prefix_sha256"]
            reset = rebuild or changed or not previous["version"]
            if reset:
                state = {
                    "generation": state["generation"] + 1,
                    "offset": 0,
                    "line": 0,
                    "count": 0,
                    "pages": [],
                    "index_bytes": 0,
                    "reset_reason": "explicit_rebuild"
                    if rebuild
                    else "source_changed"
                    if changed
                    else "initial",
                }
            else:
                state = {**state, "pages": list(state["pages"])}
            end = content.rfind(b"\n") + 1
            page, consumed = [], 0
            while state["offset"] < end and len(page) < batch_size:
                start = state["offset"]
                stop = content.index(b"\n", start) + 1
                if stop - start > BATCH_BYTES:
                    raise ValueError(
                        "An index row exceeds the admitted 4 MiB batch; inspect its source directly"
                    )
                if consumed + stop - start > BATCH_BYTES:
                    break
                line = content[start:stop]
                state["line"] += 1
                state["offset"] = stop
                consumed += len(line)
                if not line.strip():
                    continue
                record = json.loads(line)
                if not isinstance(record, dict) or not isinstance(
                    record.get("task_id"), str
                ):
                    raise TypeError("Index source requires native task records")
                source = {
                    "run_id": run_id,
                    "line": state["line"],
                    "sha256": contracts.digest(record),
                }
                summary = public_record(source, record, mask=self.mask)
                public = public_record(source, record, detail=True, mask=self.mask)
                text = contracts.canonical(public).encode()
                page.append(
                    {
                        "observation": summary,
                        "search_text": text[:SEARCH_BYTES].decode(
                            "utf-8", errors="ignore"
                        ),
                        "search_truncated": len(text) > SEARCH_BYTES,
                    }
                )
            if page:
                body = {"run_id": run_id, "items": page}
                identity = contracts.digest(body)
                try:
                    self._object(db, "observation_page", identity)
                except FileNotFoundError:
                    self._save_object(db, "observation_page", identity, 0, body)
                state["pages"].append(identity)
                state["count"] += len(page)
                state["index_bytes"] += len(contracts.canonical(body).encode())
                if state["index_bytes"] > SOURCE_LIMIT or state["count"] > 100000:
                    raise ValueError("Index exceeds its 64 MiB/100000-row admission")
            latest = self._source(run_id)
            if not latest.startswith(content):
                raise ReviewConflict(
                    "Source changed during index admission; retry from its current version"
                )
            state.update(
                prefix_sha256=_sha(content[: state["offset"]]),
                source_sha256=_sha(content),
                source_bytes=len(content),
                pending_tail_bytes=len(content) - end,
                completeness="committed_prefix",
                job_completion="independent",
            )
            return self._save_object(
                db, "observation_index", run_id, previous["version"], state
            )

        return self._write(request_id, payload, action)

    def query(
        self,
        *,
        run_id,
        search="",
        filters=None,
        sort="line",
        descending=False,
        cursor=None,
        limit=50,
    ):
        query = query_contract(
            search, [] if filters is None else filters, sort, descending
        )
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Index pages require 1–100 observations")
        content = self._source(run_id)
        with self._read() as db:
            revision = self._current(db, run_id)
            state = revision["content"]
            if not revision["version"]:
                raise FileNotFoundError(
                    "Source index is unavailable; admit its first batch"
                )
            if _sha(content[: state["offset"]]) != state["prefix_sha256"]:
                raise ReviewConflict("Indexed source changed; rebuild before querying")
            offset, watermark = 0, state["line"]
            if cursor:
                try:
                    saved = json.loads(base64.urlsafe_b64decode(cursor))
                    if (
                        set(saved)
                        != {
                            "run_id",
                            "generation",
                            "query",
                            "watermark",
                            "offset",
                            "basis",
                        }
                        or saved["run_id"] != run_id
                        or saved["generation"] != state["generation"]
                        or saved["query"] != contracts.digest(query)
                    ):
                        raise ReviewConflict("Index/query changed; restart pagination")
                    offset, watermark = saved["offset"], saved["watermark"]
                    if (
                        type(offset) is not int
                        or offset < 0
                        or type(watermark) is not int
                        or not 0 <= watermark <= state["line"]
                    ):
                        raise ValueError("Invalid index cursor")
                except (TypeError, KeyError, ValueError) as error:
                    if isinstance(error, ReviewConflict):
                        raise
                    raise ValueError("Invalid index cursor") from error
            rows = [
                self.mask(item)
                for identity in state["pages"]
                for item in self._object(db, "observation_page", identity)["content"][
                    "items"
                ]
                if item["observation"]["source"]["line"] <= watermark
            ]
        basis = contracts.digest(rows)
        if cursor and basis != saved["basis"]:
            raise ReviewConflict("Index projection changed; restart pagination")
        matched = [
            row
            for row in rows
            if search.casefold() in row["search_text"].casefold()
            and all(_matches(row["observation"], rule) for rule in query["filters"])
        ]
        matched.sort(
            key=lambda row: (
                _field(row["observation"], sort) is None,
                _field(row["observation"], sort),
                row["observation"]["source"]["line"],
            ),
            reverse=descending,
        )
        page = matched[offset : offset + limit]
        next_cursor = None
        if offset + len(page) < len(matched):
            next_cursor = base64.urlsafe_b64encode(
                contracts.canonical(
                    {
                        "run_id": run_id,
                        "generation": state["generation"],
                        "query": contracts.digest(query),
                        "watermark": watermark,
                        "offset": offset + len(page),
                        "basis": basis,
                    }
                ).encode()
            ).decode()
        return {
            "items": [
                {**row["observation"], "search_truncated": row["search_truncated"]}
                for row in page
            ],
            "cursor": next_cursor,
            "total": len(matched),
            "watermark_line": watermark,
            "generation": state["generation"],
            "source_prefix_sha256": state["prefix_sha256"],
            "completeness": "indexed_committed_prefix",
            "job_completion": "independent",
        }
