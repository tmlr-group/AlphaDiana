"""Versioned offline gate policy and explicitly approved baseline identity."""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone

from alphadiana.results.artifacts import Artifacts
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import rows
from alphadiana.results.statistics import RunStatistics
from alphadiana.services.research.experiments import ExperimentWorkspace


def gate_exit_code(state):
    if state == "pass":
        return 0
    if state in {"quality_regression", "critical_regression"}:
        return 1
    if state in {
        "unapproved_baseline",
        "stale_baseline",
        "insufficient_coverage",
        "incomplete_evidence",
        "no_data",
    }:
        return 2
    if state in {"execution_failure", "evaluation_failure"}:
        return 3
    raise ValueError("unsupported canonical gate outcome")


def _outcome(base, state, **details):
    result = {**base, **details, "state": state, "exit_code": gate_exit_code(state)}
    result["decision_sha256"] = contracts.digest(result)
    return result


class GateWorkspace(ExperimentWorkspace):
    def decisions(self):
        return self.objects("gate_decision")

    def record_gate(
        self, *, policy, baseline, candidate, approved_baseline=None, request_id
    ):
        payload = {
            "operation": "record_gate",
            "policy": policy,
            "baseline": baseline,
            "candidate": candidate,
            "approved_baseline": approved_baseline,
        }
        retained = self.retained_receipt(request_id, payload)
        if retained is not None:
            return retained
        before = {run: rows(self.root, run)[0] for run in (baseline, candidate)}
        manifests = {
            run: Artifacts(self.root / f"{run}.jsonl").manifest() for run in before
        }
        decision = self.evaluate_gate(
            policy=policy,
            baseline=baseline,
            candidate=candidate,
            approved_baseline=approved_baseline,
        )
        if any(rows(self.root, run)[0] != content for run, content in before.items()):
            raise ValueError("Gate sources changed before recording")
        if any(
            Artifacts(self.root / f"{run}.jsonl").manifest() != manifest
            for run, manifest in manifests.items()
        ):
            raise ValueError("Gate manifests changed before recording")
        content = {
            "decision": decision,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "source_watermarks": {
                run: {
                    "result_sha256": hashlib.sha256(raw).hexdigest(),
                    "manifest_sha256": contracts.digest(manifests[run]),
                }
                for run, raw in before.items()
            },
        }
        identity = contracts.digest(
            {"decision": decision, "sources": content["source_watermarks"]}
        )

        def action(db):
            existing = db.execute(
                "SELECT 1 FROM objects WHERE kind='gate_decision' AND id=?", (identity,)
            ).fetchone()
            return (
                self._object(db, "gate_decision", identity)
                if existing
                else self._save_object(db, "gate_decision", identity, 0, content)
            )

        return self._write(request_id, payload, action)

    def policies(self):
        return self.objects("gate_policy")

    def baselines(self):
        return self.objects("approved_baseline")

    def save_policy(self, *, policy_id, expected_version, content, request_id):
        fields = {
            "schema",
            "name",
            "minimum_coverage",
            "maximum_regression",
            "critical_cases",
            "require_approved_baseline",
        }
        if (
            not isinstance(content, dict)
            or set(content) != fields
            or content["schema"] != "diana.gate-policy.v1"
        ):
            raise ValueError("invalid versioned gate policy")
        contracts.text(content["name"], "policy name")
        if (
            type(content["minimum_coverage"]) not in {int, float}
            or not 0 < content["minimum_coverage"] <= 1
            or type(content["maximum_regression"]) not in {int, float}
            or not math.isfinite(content["maximum_regression"])
            or content["maximum_regression"] < 0
        ):
            raise ValueError(
                "gate thresholds must be finite and coverage must be in (0,1]"
            )
        if (
            not isinstance(content["critical_cases"], list)
            or len(content["critical_cases"]) > 1000
            or len(set(content["critical_cases"])) != len(content["critical_cases"])
            or any(not isinstance(v, str) or not v for v in content["critical_cases"])
            or type(content["require_approved_baseline"]) is not bool
        ):
            raise ValueError(
                "gate policy requires explicit critical cases and baseline approval policy"
            )
        return self._write(
            request_id,
            {
                "operation": "save_gate_policy",
                "id": policy_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_object(
                db, "gate_policy", policy_id, expected_version, content
            ),
        )

    def approve_baseline(self, *, baseline_id, expected_version, run_id, request_id):
        raw, _ = rows(self.root, run_id)
        source = Artifacts(self.root / f"{run_id}.jsonl")
        manifest = source.manifest()
        statistics = RunStatistics.from_records(source.records(latest=False), manifest)
        if (
            not statistics.valid
            or type(manifest.get("expected_sample_count")) is not int
            or manifest["expected_sample_count"] <= 0
            or len(statistics.valid) != statistics.expected_sample_count
            or any(r.get("error") for r in statistics.results)
        ):
            raise ValueError("baseline approval requires complete valid evidence")
        if rows(self.root, run_id)[0] != raw:
            raise ValueError("baseline changed during approval")
        content = {
            "schema": "diana.approved-baseline.v1",
            "run_id": run_id,
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "manifest_sha256": contracts.digest(manifest),
            "approved_by": self.actor.subject if self.actor else "local",
        }
        if (
            manifest.get("config_metadata", {}).get("metadata", {}).get("campaign_plan")
            is not None
        ):
            facts = self.populations(run_ids=[run_id])["runs"][0]
            if (
                facts["binding_state"] != "verified_recorded_binding"
                or facts["campaign"].get("runtime_identity_status") != "available"
            ):
                raise ValueError(
                    "baseline approval requires a complete recorded campaign runtime binding"
                )
            content["campaign_binding_sha256"] = facts["campaign"]["binding_sha256"]
        return self._write(
            request_id,
            {
                "operation": "approve_baseline",
                "id": baseline_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_object(
                db, "approved_baseline", baseline_id, expected_version, content
            ),
        )

    def evaluate_gate(self, *, policy, baseline, candidate, approved_baseline=None):
        if not isinstance(policy, dict) or set(policy) != {"id", "version"}:
            raise ValueError("gate requires an exact versioned policy")
        if approved_baseline is not None and (
            not isinstance(approved_baseline, dict)
            or set(approved_baseline) != {"id", "version"}
        ):
            raise ValueError("approved baseline requires an exact id and version")
        with self._read() as db:
            revision = self._object(db, "gate_policy", policy["id"], policy["version"])
            approval = (
                self._object(
                    db,
                    "approved_baseline",
                    approved_baseline["id"],
                    approved_baseline["version"],
                )
                if isinstance(approved_baseline, dict)
                and set(approved_baseline) == {"id", "version"}
                else None
            )
        config = revision["content"]
        base = {
            "schema": "diana.gate-decision.v1",
            "policy": {
                "id": revision["id"],
                "version": revision["version"],
                "sha256": revision["sha256"],
            },
            "baseline": baseline,
            "candidate": candidate,
            "approved_baseline": {
                "id": approval["id"],
                "version": approval["version"],
                "sha256": approval["sha256"],
            }
            if approval
            else None,
        }
        if config["require_approved_baseline"] and approval is None:
            return _outcome(base, "unapproved_baseline")
        if approval:
            raw, _ = rows(self.root, baseline)
            manifest = Artifacts(self.root / f"{baseline}.jsonl").manifest()
            if (
                approval["content"]["run_id"] != baseline
                or approval["content"]["source_sha256"]
                != hashlib.sha256(raw).hexdigest()
                or approval["content"]["manifest_sha256"] != contracts.digest(manifest)
            ):
                return _outcome(base, "stale_baseline")
        comparison = self.comparison_gate(
            baseline=baseline,
            candidate=candidate,
            minimum_coverage=config["minimum_coverage"],
            maximum_regression=config["maximum_regression"],
        )
        if approval:
            campaign = comparison["variants"][0]["campaign"]
            actual = campaign.get("binding_sha256") if campaign else None
            if actual != approval["content"].get("campaign_binding_sha256"):
                return _outcome(base, "stale_baseline")
        observed_cases = {row["task_id"] for row in comparison["per_case"]}
        critical_missing = [
            identity
            for identity in config["critical_cases"]
            if identity not in observed_cases
        ]
        critical_regressions = sorted(
            {
                row["task_id"]
                for row in comparison["per_case"]
                if row["task_id"] in config["critical_cases"] and row["delta"] < 0
            }
        )
        state = (
            "evaluation_failure"
            if comparison["evaluation_failures"]
            else "execution_failure"
            if comparison["execution_failures"]
            else "critical_regression"
            if critical_regressions
            else "insufficient_coverage"
            if critical_missing
            else "quality_regression"
            if comparison["state"] == "fail"
            else comparison["state"]
        )
        return _outcome(
            base,
            state,
            comparison=comparison,
            critical_missing=critical_missing,
            critical_regressions=critical_regressions,
        )
