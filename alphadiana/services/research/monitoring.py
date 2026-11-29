"""Canonical workspace populations, portable dashboards and durable alert states."""

from __future__ import annotations

import json
import math
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from alphadiana.analysis.measurements import measured_usage
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict, rows
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.results.statistics import RunStatistics
from alphadiana.services.research.evidence import workspace_artifacts

_QUERY_KEYS = {
    "population",
    "metric",
    "aggregation",
    "run_ids",
    "rubric_id",
    "dimension",
    "filters",
    "breakdown",
    "time_basis",
    "from_time",
    "to_time",
    "limit",
}
_FILTERS = {"agent", "environment", "release", "task_id", "evaluator", "gate", "state"}
_SCOPES = {
    "run_samples": {"accuracy", "score", "seconds", "output_tokens"},
    "review_scores": {"value"},
    "studio_calls": {"seconds", "output_tokens", "input_tokens", "calls"},
    "evaluator_scores": {"value"},
    "gate_decisions": {"pass", "coverage", "decisions"},
}


def timestamp(value):
    if not isinstance(value, str):
        raise TypeError("timestamp must be timezone-aware ISO text")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp requires an explicit timezone")
    return parsed.astimezone(timezone.utc)


def validate_query(query):
    if not isinstance(query, dict) or set(query) != _QUERY_KEYS:
        raise ValueError(
            "metric query fields do not match the versioned query contract"
        )
    if (
        query["population"] not in _SCOPES
        or query["metric"] not in _SCOPES[query["population"]]
    ):
        raise ValueError("metric is unavailable for this population")
    if query["aggregation"] not in {"mean", "sum", "count", "rate"}:
        raise ValueError("unsupported aggregation")
    if query["metric"] == "accuracy" and query["aggregation"] != "rate":
        raise ValueError("accuracy uses its canonical requested-sample denominator")
    if query["metric"] != "accuracy" and query["aggregation"] == "rate":
        raise ValueError("rate is reserved for canonical accuracy")
    if query["breakdown"] not in {
        None,
        "run",
        "agent",
        "environment",
        "release",
        "day",
        "evaluator",
        "gate",
        "state",
    }:
        raise ValueError("unsupported breakdown")
    if query["time_basis"] not in {"execution", "recorded", "accepted"}:
        raise ValueError("time_basis must be execution, recorded or accepted")
    if (query["from_time"] is None) != (query["to_time"] is None):
        raise ValueError("a bounded time query requires both endpoints")
    if query["from_time"] is not None and timestamp(query["from_time"]) >= timestamp(
        query["to_time"]
    ):
        raise ValueError("invalid time window")
    if type(query["limit"]) is not int or not 1 <= query["limit"] <= 10000:
        raise ValueError("query limit must be 1–10000")
    if (
        not isinstance(query["filters"], dict)
        or set(query["filters"]) - _FILTERS
        or any(not isinstance(v, str) for v in query["filters"].values())
    ):
        raise ValueError("unsupported cohort filters")
    if (
        not isinstance(query["run_ids"], list)
        or len(query["run_ids"]) > 50
        or len(set(query["run_ids"])) != len(query["run_ids"])
    ):
        raise ValueError("select at most 50 unique runs")
    if query["population"] == "run_samples" and not query["run_ids"]:
        raise ValueError("run_samples requires saved run IDs")
    if query["population"] in {"review_scores", "evaluator_scores"} and (
        not isinstance(query["rubric_id"], str) or not query["dimension"]
    ):
        raise ValueError("score queries require an exact rubric and dimension")
    return query


def empty_query(population="run_samples", metric="score", run_ids=None):
    return {
        "population": population,
        "metric": metric,
        "aggregation": "mean",
        "run_ids": run_ids or [],
        "rubric_id": None,
        "dimension": None,
        "filters": {},
        "breakdown": None,
        "time_basis": "execution",
        "from_time": None,
        "to_time": None,
        "limit": 1000,
    }


class MonitoringWorkspace(WorkspaceStore):
    _query_slots = threading.BoundedSemaphore(4)

    def __init__(self, results_dir, *, actor=None, mask=None, targets=None):
        super().__init__(results_dir, actor=actor, mask=mask)
        self.targets = targets

    def query_metrics(self, *, query, cancellation=None):
        validate_query(query)
        if not self._query_slots.acquire(blocking=False):
            raise RuntimeError("monitoring concurrency limit reached")
        try:
            return self._query(query, cancellation)
        finally:
            self._query_slots.release()

    def _query(self, query, cancellation):
        def check():
            if cancellation is not None and cancellation.is_set():
                raise InterruptedError("monitoring query cancelled")

        check()
        facts, provenance, expected = [], [], {}
        unknown_time = 0
        total_source_bytes = 0
        if query["population"] == "run_samples":
            scorer_identities = set()
            for run in query["run_ids"]:
                check()
                content, retained = rows(self.root, run)
                total_source_bytes += len(content)
                if total_source_bytes > 64 * 1024 * 1024:
                    raise ValueError("monitoring sources exceed the 64 MiB profile")
                with workspace_artifacts(self.root, run) as source:
                    manifest = source.manifest()
                    canonical = RunStatistics.from_records(
                        source.records(latest=False), manifest
                    )
                    references = {
                        (r["task_id"], r.get("sample_index", 0)): ref
                        for ref, r in retained
                    }
                    raw_by_id = {
                        (r["task_id"], r.get("sample_index", 0)): r for _, r in retained
                    }
                    expected[run] = canonical.expected_sample_count
                    valid_ids = {
                        (r["task_id"], r.get("sample_index", 0))
                        for r in canonical.valid
                    }
                    if len(facts) + len(canonical.results) > 100000:
                        raise ValueError(
                            "monitoring population exceeds 100000 observations"
                        )
                    for record in canonical.results:
                        check()
                        key = record["task_id"], record.get("sample_index", 0)
                        value = None
                        metric = query["metric"]
                        if metric == "accuracy":
                            value = (
                                1
                                if key in valid_ids and record.get("correct") is True
                                else 0
                            )
                        elif metric == "score":
                            value = record.get("score") if key in valid_ids else None
                            scorer_identities.add(
                                contracts.digest(
                                    {
                                        "scorer": record.get("scorer_name"),
                                        "contract": record.get(
                                            "score_contract",
                                            manifest.get("score_contract"),
                                        ),
                                        "config": record.get("scorer_config"),
                                    }
                                )
                            )
                        elif metric == "seconds":
                            value = record.get("wall_time_sec")
                        else:
                            value = measured_usage(source, record).output_tokens
                        meta = record.get("metadata") or {}
                        task_meta = record.get("task_metadata") or {}
                        execution_time = meta.get("execution_started_at")
                        facts.append(
                            {
                                "value": value,
                                "scored": key in valid_ids,
                                "source": references[key],
                                "run": run,
                                "task_id": record["task_id"],
                                "agent": record.get("agent_name", "unknown"),
                                "environment": meta.get("environment", "unknown"),
                                "release": meta.get("release", "unknown"),
                                "execution": execution_time,
                                "recorded": raw_by_id[key].get("timestamp"),
                                "accepted": None,
                                "case_binding": {
                                    "freeze_id": task_meta.get("review_freeze"),
                                    "id": record["task_id"],
                                    "version": task_meta.get("review_case_version"),
                                }
                                if manifest.get("benchmark_name") == "review_cases"
                                and task_meta.get("review_freeze")
                                == manifest.get("config_metadata", {})
                                .get("benchmark_config", {})
                                .get("freeze_id")
                                else None,
                            }
                        )
                    from hashlib import sha256

                    if rows(self.root, run)[0] != content:
                        raise ReviewConflict("Source changed during monitoring query")
                    provenance.append(
                        {"run_id": run, "sha256": sha256(content).hexdigest()}
                    )
            if len(scorer_identities) > 1:
                raise ValueError(
                    "score query mixes incompatible scorer contracts/configurations"
                )
        elif query["population"] == "review_scores":
            with self._read() as db:
                definition_row = db.execute(
                    "SELECT body FROM rubrics WHERE id=?", (query["rubric_id"],)
                ).fetchone()
                if definition_row is None:
                    raise FileNotFoundError("rubric is unavailable")
                definition = json.loads(definition_row["body"])
                dimensions = {d["name"]: d for d in definition["dimensions"]}
                if query["dimension"] not in dimensions:
                    raise ValueError("dimension does not belong to the selected rubric")
                if (
                    dimensions[query["dimension"]]["type"] not in {"numeric", "boolean"}
                    and query["aggregation"] != "count"
                ):
                    raise ValueError(
                        "text/categorical dimensions support count, not numeric aggregation"
                    )
                # Accepted latest revisions form the declared current review population.
                for row in db.execute(
                    "SELECT r.body FROM reviews r JOIN items i ON i.accepted_id=r.id ORDER BY r.rowid"
                ):
                    accepted = json.loads(row["body"])
                    if accepted["rubric_id"] != query["rubric_id"]:
                        continue
                    observation = accepted["review"]["values"][query["dimension"]]
                    facts.append(
                        {
                            "value": observation.get("value")
                            if observation["state"] == "present"
                            else None,
                            "value_state": observation["state"],
                            "source": accepted["source"],
                            "run": accepted["source"]["run_id"],
                            "task_id": "review:" + accepted["id"],
                            "agent": accepted["review"]["authority"],
                            "environment": "unknown",
                            "release": "unknown",
                            "accepted": accepted["accepted_at"],
                            "execution": None,
                            "recorded": None,
                        }
                    )
                    provenance.append(
                        {
                            "review_id": accepted["id"],
                            "sha256": contracts.digest(accepted),
                        }
                    )
        elif query["population"] in {"evaluator_scores", "gate_decisions"}:
            from alphadiana.services.research.monitoring_facts import assessment_facts

            facts, provenance = assessment_facts(self, query, check)
        else:
            with self._read() as db:
                for row in db.execute(
                    "SELECT body,status FROM executions ORDER BY rowid"
                ):
                    execution = json.loads(row["body"])
                    # Provider/evaluator/assistant costs keep their own request identities.
                    for result in execution.get("results", []):
                        usage = result.get("usage") or {}
                        value = (
                            1
                            if query["metric"] == "calls"
                            else result.get("seconds")
                            if query["metric"] == "seconds"
                            else usage.get("completion_tokens")
                            if query["metric"] == "output_tokens"
                            else usage.get("prompt_tokens")
                        )
                        facts.append(
                            {
                                "value": value,
                                "source": {
                                    "execution_id": execution["id"],
                                    "request_id": result["request_id"],
                                },
                                "run": execution["id"],
                                "task_id": result["request_id"],
                                "agent": execution["kind"],
                                "environment": "native",
                                "release": "unknown",
                                "execution": result.get("execution_started_at"),
                                "recorded": None,
                                "accepted": None,
                            }
                        )
                    provenance.append(
                        {
                            "execution_id": execution["id"],
                            "sha256": contracts.digest(execution),
                            "state": row["status"],
                        }
                    )
        selected = []
        for fact in facts:
            check()
            if query["run_ids"] and fact["run"] not in query["run_ids"]:
                continue
            if any(fact.get(key) != value for key, value in query["filters"].items()):
                continue
            at = fact.get(query["time_basis"])
            if query["from_time"] is not None:
                if at is None:
                    unknown_time += 1
                    continue
                if (
                    not timestamp(query["from_time"])
                    <= timestamp(at)
                    < timestamp(query["to_time"])
                ):
                    continue
            if query["breakdown"] == "day":
                if at is None:
                    unknown_time += 1
                    continue
                fact["day"] = timestamp(at).date().isoformat()
            selected.append(fact)
        from alphadiana.services.research.monitoring_facts import related_work

        related_work(self, selected[: query["limit"]], check)
        groups = defaultdict(list)
        for fact in selected:
            groups[
                fact.get(query["breakdown"], "all") if query["breakdown"] else "all"
            ].append(fact)
        if len(groups) > 200:
            raise ValueError("monitoring breakdown exceeds 200 groups")
        values = []
        complete_population = (
            not query["filters"]
            and query["from_time"] is None
            and query["breakdown"] in {None, "run"}
        )
        for group, members in groups.items():
            measured = [f["value"] for f in members if f["value"] is not None]
            numeric = [
                float(v)
                for v in measured
                if isinstance(v, (int, float)) and math.isfinite(v)
            ]
            aggregation = query["aggregation"]
            denominator = len(numeric)
            if aggregation == "rate":
                runs = {f["run"] for f in members}
                denominator = (
                    sum(expected[r] for r in runs)
                    if complete_population
                    else len(members)
                )
                value = sum(numeric) / denominator if denominator else None
            elif aggregation == "count":
                denominator = len(members)
                value = len(measured) if members else None
            elif not numeric:
                value = None
            elif aggregation == "sum":
                value = sum(numeric)
            else:
                value = sum(numeric) / len(numeric)
            values.append(
                {
                    "group": group,
                    "value": value,
                    "observed": len(members),
                    "measured": len(measured),
                    "missing": len(members) - len(measured),
                    "denominator": denominator,
                }
            )
        measured_count = sum(f["value"] is not None for f in selected)
        coverage = {
            "population": query["population"],
            "observed": len(selected),
            "measured": measured_count,
            "missing": len(selected) - measured_count,
            "unknown_time": unknown_time,
            "requested": sum(expected.values())
            if expected and complete_population
            else None,
            "time_basis": query["time_basis"],
            "selection": "requested_samples"
            if complete_population and expected
            else "observed_filtered_population",
        }
        unscored = sum(f.get("scored") is False for f in selected)
        coverage["unscored"] = unscored
        partial = (
            unscored
            or unknown_time
            or coverage["missing"]
            or (
                coverage["requested"] is not None
                and len(selected) < coverage["requested"]
            )
        )
        result = {
            "schema": "diana.metrics.v1",
            "query": query,
            "values": values,
            "coverage": coverage,
            "state": "no_data"
            if not selected
            else "partial"
            if partial
            else "complete",
            "sources": selected[: query["limit"]],
            "truncated": len(selected) > query["limit"],
            "provenance": provenance,
        }
        result["snapshot_sha256"] = contracts.digest(result)
        return result

    def save_dashboard(self, *, dashboard_id, expected_version, content, request_id):
        if (
            not isinstance(content, dict)
            or set(content) != {"schema", "name", "widgets", "layout"}
            or content["schema"] != "diana.dashboard.v1"
        ):
            raise ValueError("unsupported dashboard schema")
        contracts.text(content["name"], "dashboard name")
        if (
            not isinstance(content["widgets"], list)
            or not 1 <= len(content["widgets"]) <= 20
            or not isinstance(content["layout"], list)
        ):
            raise ValueError("dashboard requires 1–20 widgets and ordered layout")
        ids = []
        for widget in content["widgets"]:
            if (
                not isinstance(widget, dict)
                or set(widget) != {"key", "name", "query", "view"}
                or widget["view"] not in {"table", "bar", "line", "pulse"}
            ):
                raise ValueError("invalid portable widget")
            contracts.text(widget["key"], "widget key")
            contracts.text(widget["name"], "widget name")
            validate_query(widget["query"])
            ids.append(widget["key"])
        if (
            len(set(ids)) != len(ids)
            or len(content["layout"]) != len(ids)
            or set(content["layout"]) != set(ids)
        ):
            raise ValueError("dashboard layout must name every widget exactly once")
        return self._write(
            request_id,
            {
                "operation": "save_dashboard",
                "id": dashboard_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_object(
                db, "dashboard", dashboard_id, expected_version, content
            ),
        )

    def dashboards(self):
        return self.objects("dashboard")

    def save_alert(self, *, alert_id, expected_version, content, request_id):
        fields = {
            "name",
            "query",
            "comparison",
            "warning",
            "alert",
            "window_seconds",
            "cooldown_seconds",
            "renotify_seconds",
            "no_data",
            "enabled",
            "action",
        }
        if not isinstance(content, dict) or set(content) != fields:
            raise ValueError("alert fields do not match the versioned contract")
        contracts.text(content["name"], "alert name")
        validate_query(content["query"])
        if (
            content["comparison"] not in {"gt", "lt"}
            or content["no_data"] not in {"ignore", "notify"}
            or type(content["enabled"]) is not bool
        ):
            raise ValueError("invalid alert comparison/no-data/activation policy")
        for field in ("warning", "alert"):
            if type(content[field]) not in {int, float} or not math.isfinite(
                content[field]
            ):
                raise ValueError("alert thresholds must be finite")
        if (
            content["comparison"] == "gt" and content["warning"] > content["alert"]
        ) or (content["comparison"] == "lt" and content["warning"] < content["alert"]):
            raise ValueError("warning threshold must precede alert severity")
        for field in ("window_seconds", "cooldown_seconds", "renotify_seconds"):
            if (
                type(content[field]) is not int
                or content[field] < 0
                or content[field] > 31536000
            ):
                raise ValueError("alert durations must be bounded nonnegative integers")
        if (
            not content["window_seconds"]
            or not isinstance(content["action"], dict)
            or set(content["action"]) != {"type", "destination"}
            or content["action"]["type"] not in {"inbox", "webhook", "review_draft"}
        ):
            raise ValueError(
                "alert requires a bounded window and admitted inbox/webhook destination"
            )
        if content["action"]["type"] == "review_draft":
            if content["query"]["population"] == "studio_calls":
                raise ValueError("review actions require saved source observations")
            with self._read() as db:
                if (
                    db.execute(
                        "SELECT 1 FROM rubrics WHERE id=?",
                        (content["action"]["destination"],),
                    ).fetchone()
                    is None
                ):
                    raise ValueError("review action requires an available rubric")
        if content["action"]["type"] == "webhook":
            if self.targets is None:
                raise ValueError(
                    "webhook alert requires configured server destinations"
                )
            self.targets.fingerprint(content["action"]["destination"])
        return self._write(
            request_id,
            {
                "operation": "save_alert",
                "id": alert_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_object(
                db, "alert", alert_id, expected_version, content
            ),
        )

    def alerts(self):
        return self.objects("alert")

    def evaluate_alert(
        self, *, alert_id, version, window_end, request_id, cancellation=None
    ):
        end = timestamp(window_end)
        with self._read() as db:
            rule = self._object(db, "alert", alert_id, version)
        config = rule["content"]
        if not config["enabled"]:
            raise ValueError("alert is disabled")
        query = {
            **config["query"],
            "from_time": (
                end - timedelta(seconds=config["window_seconds"])
            ).isoformat(),
            "to_time": end.isoformat(),
        }
        result = self.query_metrics(query=query, cancellation=cancellation)
        measured = [v["value"] for v in result["values"] if v["value"] is not None]
        if len(measured) > 1:
            raise ValueError("alert query must aggregate to one value")
        value = measured[0] if measured else None
        compare = (
            (lambda x, threshold: x > threshold)
            if config["comparison"] == "gt"
            else (lambda x, threshold: x < threshold)
        )
        state = (
            "no_data"
            if value is None
            else "alert"
            if compare(value, config["alert"])
            else "warning"
            if compare(value, config["warning"])
            else "healthy"
        )

        def action(db):
            previous = db.execute(
                "SELECT version,body FROM objects WHERE kind='alert_state' AND id=? ORDER BY version DESC LIMIT 1",
                (alert_id,),
            ).fetchone()
            prior = json.loads(previous["body"]) if previous else None
            if prior and timestamp(prior["window_end"]) > end:
                raise ReviewConflict(
                    "An older alert window cannot replace the current state"
                )
            if prior and prior["window_end"] == end.isoformat():
                if prior["snapshot_sha256"] != result["snapshot_sha256"]:
                    raise ReviewConflict(
                        "Late data changed an already evaluated alert window"
                    )
                return prior
            notified_state = (
                prior.get(
                    "last_notified_state",
                    prior["state"] if prior.get("last_notified") else None,
                )
                if prior
                else None
            )
            transition = notified_state != state
            since_notice = (
                (end - timestamp(prior["last_notified"])).total_seconds()
                if prior and prior.get("last_notified")
                else float("inf")
            )
            renotify = (
                bool(config["renotify_seconds"])
                and since_notice >= config["renotify_seconds"]
            )
            notify = state != "healthy" or notified_state in {
                "warning",
                "alert",
                "no_data",
            }
            notify = (
                notify
                and (state != "no_data" or config["no_data"] == "notify")
                and since_notice >= config["cooldown_seconds"]
                and (transition or renotify)
            )
            body = {
                "alert_id": alert_id,
                "rule_version": version,
                "state": state,
                "value": value,
                "window_end": end.isoformat(),
                "snapshot_sha256": result["snapshot_sha256"],
                "last_notified": end.isoformat()
                if notify
                else prior.get("last_notified")
                if prior
                else None,
                "last_notified_state": state if notify else notified_state,
                "delivery_id": None,
                "coverage": result["coverage"],
                "sources": result["sources"],
            }
            if notify:
                identity = contracts.digest(
                    {
                        "alert": alert_id,
                        "version": version,
                        "window_end": body["window_end"],
                        "state": state,
                    }
                )
                delivery = {
                    "id": identity,
                    "kind": config["action"]["type"],
                    "destination": config["action"]["destination"],
                    "event": {
                        "alert_id": alert_id,
                        "state": state,
                        "window_end": body["window_end"],
                        "source_ids": [f["source"] for f in result["sources"]],
                        "selection_truncated": result["truncated"],
                    },
                    "attempts": 0,
                }
                if delivery["kind"] == "webhook":
                    if self.targets is None:
                        raise ValueError(
                            "webhook alert requires configured server destinations"
                        )
                    delivery["target_sha256"] = self.targets.fingerprint(
                        delivery["destination"]
                    )
                db.execute(
                    "INSERT OR IGNORE INTO deliveries VALUES (?,?,'pending')",
                    (identity, contracts.canonical(delivery)),
                )
                body["delivery_id"] = identity
            self._save_object(
                db,
                "alert_state",
                alert_id,
                previous["version"] if previous else 0,
                body,
            )
            return body

        return self._write(
            request_id,
            {
                "operation": "evaluate_alert",
                "id": alert_id,
                "version": version,
                "window_end": window_end,
            },
            action,
        )

    def inbox(self):
        with self._read() as db:
            return [
                {**json.loads(row["body"]), "status": row["status"]}
                for row in db.execute(
                    "SELECT body,status FROM deliveries ORDER BY rowid DESC LIMIT 200"
                )
            ]
