"""Durable live/backfill admission around existing evaluator and execution owners."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from alphacore.storage import FileLease, LeaseBusyError

from alphadiana.harness.studio.generation import budget
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.research.evaluators import (
    EvaluatorWorkspace,
    fail_pending_evaluations,
)


class EvaluationLifecycle(WorkspaceStore):
    def __init__(self, root, *, runtime, actor=None, mask=None, refresh_actor=None):
        super().__init__(root, actor=actor, mask=mask)
        self.runtime = runtime
        self.refresh_actor = refresh_actor or (lambda: self.actor)
        self.evaluators = EvaluatorWorkspace(root, actor=actor, mask=mask)

    def activations(self):
        return self.objects("evaluation_activation")

    def activation(self, *, activation_id):
        with self._read() as db:
            return self._object(db, "evaluation_activation", activation_id)

    def activate(
        self,
        *,
        rule_id,
        version,
        mode,
        max_evaluations,
        max_calls,
        limits=None,
        price_budget=None,
        dispatch=False,
        request_id,
    ):
        if type(dispatch) is not bool:
            raise TypeError("Automatic dispatch must be explicitly boolean")
        if dispatch and self.actor is not None:
            self.actor.require("trial")
        if (
            mode not in {"live", "backfill"}
            or type(max_evaluations) is not int
            or not 1 <= max_evaluations <= 1000
            or type(max_calls) is not int
            or not 0 <= max_calls <= 100
        ):
            raise ValueError(
                "Activation requires live/backfill mode and bounded lifetime population/calls"
            )
        preview = self.evaluators.preview_rule(rule_id=rule_id, version=version)
        with self._read() as db:
            rule = self._object(db, "evaluator_rule", rule_id, version)
            latest = self._object(db, "evaluator_rule", rule_id)
            definition, _ = self.evaluators._definition(
                db,
                rule["content"]["evaluator"]["id"],
                rule["content"]["evaluator"]["version"],
            )
            if latest["version"] != version or not rule["content"]["enabled"]:
                raise ValueError("Activate the current enabled rule version")
            if definition["content"]["protocol"]["scope"] != "development":
                raise ValueError(
                    "Live polling cannot admit protected calibration labels"
                )
            if definition["content"]["kind"] == "llm":
                if not max_calls:
                    raise ValueError(
                        "Model activation requires a positive lifetime call budget"
                    )
                budget(limits, calls=max_calls)
            elif max_calls or limits or price_budget:
                raise ValueError(
                    "Deterministic activations require zero model-call budget"
                )
            frozen_price = None
            if price_budget is not None:
                if not isinstance(price_budget, dict) or set(price_budget) != {
                    "catalog_id",
                    "version",
                    "max_estimated_usd",
                }:
                    raise ValueError(
                        "Price budget requires an exact catalog version and positive USD estimate"
                    )
                try:
                    amount = Decimal(str(price_budget["max_estimated_usd"]))
                except InvalidOperation as error:
                    raise ValueError(
                        "Price estimate budget must be a decimal amount"
                    ) from error
                if not amount.is_finite() or amount <= 0:
                    raise ValueError(
                        "Price estimate budget must be positive and finite"
                    )
                catalog = self._object(
                    db,
                    "price_catalog",
                    price_budget["catalog_id"],
                    price_budget["version"],
                )
                provider = self._object(
                    db,
                    "connection",
                    definition["content"]["connection"]["id"],
                    definition["content"]["connection"]["version"],
                )
                entry = next(
                    (
                        entry
                        for entry in catalog["content"]["models"]
                        if entry["model"] == provider["content"]["model"]
                    ),
                    None,
                )
                if entry is None:
                    raise ValueError(
                        "Model is missing from the price budget's frozen catalog"
                    )
                frozen_price = {
                    "catalog": catalog,
                    "entry": entry,
                    "max_estimated_usd": str(amount),
                }
        content = {
            "schema": "diana.evaluation-activation.v1",
            "rule_id": rule_id,
            "rule_version": version,
            "rule_sha256": rule["sha256"],
            "mode": mode,
            "state": "active",
            "max_evaluations": max_evaluations,
            "max_calls": max_calls,
            "limits": limits,
            "dispatch": dispatch,
            "excluded_ids": preview["evaluation_ids"] if mode == "live" else [],
            "admissions": [],
            "reserved_calls": 0,
            "admitted_evaluations": 0,
            "price_budget": frozen_price,
            "reserved_estimated_usd": "0",
            "pending": None,
            "execution_ids": [],
            "owner": self.actor.subject if self.actor else "local",
            "recursion": "evaluator_and_assistant_traces_excluded",
        }

        def action(db):
            from alphadiana.results.paths import require_active_run

            for run_id in rule["content"]["run_ids"]:
                require_active_run(self.root, run_id)
            current = self._object(db, "evaluator_rule", rule_id)
            if current["version"] != version or not current["content"]["enabled"]:
                raise ReviewConflict("Rule changed before activation admission")
            for row in self.activations():
                if row["content"]["rule_id"] == rule_id and row["content"]["state"] in {
                    "active",
                    "paused",
                }:
                    raise ValueError(
                        "Pause and retire the existing activation before replacing it"
                    )
            return self._save_object(
                db, "evaluation_activation", uuid4().hex, 0, content
            )

        return self._write(
            request_id, {"operation": "evaluation.activate", "content": content}, action
        )

    def change_state(self, *, activation_id, state, request_id):
        if state not in {"active", "paused", "retired"}:
            raise ValueError("Activation state must be active, paused or retired")

        def action(db):
            row = self._object(db, "evaluation_activation", activation_id)
            body = row["content"]
            if body["state"] == "retired":
                raise ValueError("Retired activations cannot resume")
            body["state"] = state
            return self._save_object(
                db, "evaluation_activation", activation_id, row["version"], body
            )

        return self._write(
            request_id,
            {
                "operation": "evaluation.activation_state",
                "id": activation_id,
                "state": state,
            },
            action,
        )

    def step(self, *, activation_id, request_id):
        try:
            lease = FileLease.acquire(self.directory / "evaluation-admission.lock")
        except LeaseBusyError:
            raise ReviewConflict("Evaluator admission has an active owner") from None
        with lease:
            return self._step(activation_id, request_id)

    def abandon_pending(self, *, activation_id, request_id):
        """Retain spent reservations when an operator retires an unusable cut."""
        with FileLease.acquire(self.directory / "evaluation-admission.lock"):

            def action(db):
                row = self._object(db, "evaluation_activation", activation_id)
                body = row["content"]
                if body["state"] == "active" or not body["pending"]:
                    raise ValueError(
                        "Pause the activation with a pending reservation first"
                    )
                for identity in body["pending"]["evaluation_ids"]:
                    found = db.execute(
                        "SELECT body FROM objects WHERE kind='evaluation' AND id=? ORDER BY version DESC LIMIT 1",
                        (identity,),
                    ).fetchone()
                    if found:
                        import json

                        execution_id = json.loads(found[0]).get("execution_id")
                        if execution_id and db.execute(
                            "SELECT status FROM executions WHERE id=?", (execution_id,)
                        ).fetchone()[0] in {"prepared", "queued", "running"}:
                            raise ValueError(
                                "Cancel and reconcile the admitted execution before abandoning its reservation"
                            )
                body["admissions"].append(
                    {**body["pending"], "state": "abandoned; reservation retained"}
                )
                body["pending"] = None
                return self._save_object(
                    db, "evaluation_activation", activation_id, row["version"], body
                )

            return self._write(
                request_id,
                {
                    "operation": "evaluation.abandon_pending",
                    "activation_id": activation_id,
                },
                action,
            )

    def _step(self, identity, request_id):
        actor = self.refresh_actor()
        if actor is not None:
            actor.require("experiment")
        payload = {"operation": "evaluation.step", "activation_id": identity}
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        row = self.activation(activation_id=identity)
        body = row["content"]
        with self._read() as db:
            rule = self._object(db, "evaluator_rule", body["rule_id"])
        if body["state"] == "active" and (
            rule["version"] != body["rule_version"] or not rule["content"]["enabled"]
        ):

            def stale(db):
                current = self._object(db, "evaluation_activation", identity)
                value = current["content"]
                value["state"] = "paused"
                self._save_object(
                    db, "evaluation_activation", identity, current["version"], value
                )
                return {"state": "paused", "reason": "rule_version_changed"}

            return self._write(request_id, payload, stale)
        for execution_id in body["execution_ids"]:
            execution = self.runtime.recover_execution(execution_id=execution_id)
            if execution["status"] in {
                "cancelled",
                "failed",
                "uncertain",
                "interrupted",
            }:
                fail_pending_evaluations(self.runtime, execution, execution["status"])
            if execution["status"] in {"prepared", "queued", "running"}:
                if (
                    execution["status"] == "prepared"
                    and body["state"] == "active"
                    and body["dispatch"]
                ):
                    self._dispatch(execution_id)
                return self._write(
                    request_id,
                    payload,
                    lambda db, execution_id=execution_id: {
                        "state": "execution_pending",
                        "execution_id": execution_id,
                    },
                )
        if body["state"] != "active":
            return self._write(request_id, payload, lambda db: {"state": body["state"]})
        pending = body["pending"]
        if pending is None:
            preview = self.evaluators.preview_rule(
                rule_id=body["rule_id"], version=body["rule_version"]
            )
            with self._read() as db:
                existing = {
                    row[0]
                    for row in db.execute(
                        "SELECT DISTINCT id FROM objects WHERE kind='evaluation'"
                    )
                }
            selected = [
                key
                for key in preview["evaluation_ids"]
                if key not in existing and key not in body["excluded_ids"]
            ]
            eligible = len(selected)
            selected = selected[
                : min(100, body["max_evaluations"] - body["admitted_evaluations"])
            ]
            with self._read() as db:
                definition, _ = self.evaluators._definition(
                    db,
                    rule["content"]["evaluator"]["id"],
                    rule["content"]["evaluator"]["version"],
                )
            is_model = definition["content"]["kind"] == "llm"
            if is_model:
                selected = selected[
                    : min(
                        body["max_calls"] - body["reserved_calls"],
                        rule["content"]["max_calls"],
                    )
                ]
            estimate = Decimal(0)
            if selected and body["price_budget"]:
                price = body["price_budget"]
                rates = price["entry"]["usd_per_million"]
                # This is an explicit catalog reservation, not a provider billing claim.
                # Reserve the entire admitted 64 KiB public input plus rubric overhead.
                per_call = (
                    Decimal(131072)
                    * Decimal(
                        str(
                            max(
                                rates[k] for k in ("input", "cache_read", "cache_write")
                            )
                        )
                    )
                    + Decimal(body["limits"]["max_output_tokens"])
                    * Decimal(str(rates["output"]))
                ) / Decimal(1000000)
                remaining = Decimal(price["max_estimated_usd"]) - Decimal(
                    body["reserved_estimated_usd"]
                )
                if per_call and remaining < per_call * len(selected):
                    selected = selected[: max(0, int(remaining // per_call))]
                estimate = per_call * len(selected)
            if not selected:
                exhausted = (
                    bool(eligible)
                    or body["admitted_evaluations"] >= body["max_evaluations"]
                    or (is_model and body["reserved_calls"] >= body["max_calls"])
                )
                return self._write(
                    request_id,
                    payload,
                    lambda db: {
                        "state": "budget_exhausted" if exhausted else "idle",
                        "reserved_calls": body["reserved_calls"],
                        "admitted_evaluations": body["admitted_evaluations"],
                    },
                )
            pending = {
                "evaluation_ids": selected,
                "request_id": "evaluation-batch-"
                + contracts.digest([identity, selected]),
                "calls": len(selected) if is_model else 0,
                "estimated_usd": str(estimate),
            }

            def reserve(db):
                current = self._object(db, "evaluation_activation", identity)
                value = current["content"]
                if value["state"] != "active":
                    raise ValueError("Activation was paused")
                value["pending"] = pending
                value["reserved_calls"] += pending["calls"]
                value["admitted_evaluations"] += len(selected)
                value["reserved_estimated_usd"] = str(
                    Decimal(value["reserved_estimated_usd"]) + estimate
                )
                return self._save_object(
                    db, "evaluation_activation", identity, current["version"], value
                )

            self._write(
                "evaluation-reserve-" + contracts.digest(pending["request_id"]),
                {"operation": "evaluation.reserve", "id": identity, "pending": pending},
                reserve,
            )
        batch_payload = {
            "operation": "run_evaluator_rule",
            "rule_id": body["rule_id"],
            "version": body["rule_version"],
            "limits": body["limits"],
            "mode": body["mode"],
            "calibration_id": None,
            "evaluation_ids": pending["evaluation_ids"],
        }
        result = self.retained_receipt(pending["request_id"], batch_payload)
        if result is None:
            result = self.evaluators.run_rule(
                rule_id=body["rule_id"],
                version=body["rule_version"],
                limits=body["limits"],
                mode=body["mode"],
                evaluation_ids=pending["evaluation_ids"],
                request_id=pending["request_id"],
            )
        execution = result["execution"]

        # A prepared execution is durable; dispatch always remains an explicit
        # execution.start operation with fresh actor and provider authorization.
        def complete(db):
            current = self._object(db, "evaluation_activation", identity)
            value = current["content"]
            value["admissions"].append(pending)
            value["pending"] = None
            if execution and execution["id"] not in value["execution_ids"]:
                value["execution_ids"].append(execution["id"])
            self._save_object(
                db, "evaluation_activation", identity, current["version"], value
            )
            return {
                "state": "prepared" if execution else "completed",
                "evaluations": len(pending["evaluation_ids"]),
                "execution": execution,
                "reserved_calls": value["reserved_calls"],
            }

        saved = self._write(request_id, payload, complete)
        if (
            execution
            and body["dispatch"]
            and self.activation(activation_id=identity)["content"]["state"] == "active"
        ):
            self._dispatch(execution["id"])
        return saved

    def _dispatch(self, execution_id):
        actor = self.refresh_actor()
        if actor is not None:
            actor.require("experiment")
            actor.require("trial")
        return self.runtime.start_execution(
            execution_id=execution_id,
            request_id="evaluation-dispatch-" + execution_id,
            actor=actor,
        )

    def tick(self):
        active = [
            row for row in self.activations() if row["content"]["state"] == "active"
        ]
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT MAX(version) FROM objects WHERE kind='evaluation_poll' AND id='current'"
            ).fetchone()[0]
            cursor = (
                self._object(db, "evaluation_poll", "current")["content"]["cursor"]
                if previous
                else ""
            )
            selected = (
                [row for row in active if row["id"] > cursor]
                + [row for row in active if row["id"] <= cursor]
            )[:10]
            if selected and selected[-1]["id"] != cursor:
                self._save_object(
                    db,
                    "evaluation_poll",
                    "current",
                    previous or 0,
                    {"cursor": selected[-1]["id"]},
                )
            db.commit()
        results, errors = [], []
        for row in selected:
            try:
                results.append(
                    self.step(activation_id=row["id"], request_id=uuid4().hex)
                )
            except PermissionError:
                raise
            except (ValueError, RuntimeError, OSError) as error:
                errors.append(
                    {"activation_id": row["id"], "error_type": type(error).__name__}
                )
        return {
            "activations": len(selected),
            "activations_total": len(active),
            "results": results,
            "errors": errors,
            "automatic_retry": False,
        }


def retention_dependencies(db, run_ids):
    dependencies, blockers = [], []
    for row in db.execute(
        "SELECT o.id,o.version,o.body FROM objects o JOIN "
        "(SELECT id,MAX(version) v FROM objects WHERE kind='evaluation_activation' GROUP BY id) latest "
        "ON o.kind='evaluation_activation' AND o.id=latest.id AND o.version=latest.v ORDER BY o.id"
    ):
        body = json.loads(row["body"])
        rule = WorkspaceStore._object(
            db, "evaluator_rule", body["rule_id"], body["rule_version"]
        )["content"]
        if not set(run_ids).intersection(rule["run_ids"]):
            continue
        executions = [
            {
                "id": identity,
                "status": db.execute(
                    "SELECT status FROM executions WHERE id=?", (identity,)
                ).fetchone()[0],
            }
            for identity in body["execution_ids"]
        ]
        dependencies.append(
            {
                "id": row["id"],
                "version": row["version"],
                "sha256": contracts.digest(body),
                "executions": executions,
            }
        )
        if (
            body["state"] != "retired"
            or body["pending"]
            or any(
                item["status"]
                in {"prepared", "queued", "running", "uncertain", "interrupted"}
                for item in executions
            )
        ):
            blockers.append(
                {
                    "kind": "evaluation_activation",
                    "id": row["id"],
                    "reason": "retire this activation and reconcile its admitted executions before deletion",
                }
            )
    return dependencies, blockers
