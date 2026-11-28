"""Freeze Studio inputs, then submit experiments to the canonical JobManager."""

from __future__ import annotations

import hashlib
import json
import math
from uuid import uuid4

from alphacore.storage import FileLease, read_bytes

from alphadiana.analysis.campaigns import population, run_facts
from alphadiana.harness.studio.generation import budget
from alphadiana.results.paths import (
    checked_result_file,
    relative_result_path,
    require_active_run,
)
from alphadiana.results.review import contracts
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.review.workspace import ReviewWorkspace
from alphadiana.results.statistics import RunStatistics
from alphadiana.services.evaluation.models import CreateJobRequest
from alphadiana.services.research.evidence import workspace_artifacts
from alphadiana.services.research.studio import StudioWorkspace


class ExperimentWorkspace(StudioWorkspace):
    @staticmethod
    def _public(revision):
        body = revision["content"]
        return {
            "id": revision["id"],
            "version": revision["version"],
            "sha256": revision["sha256"],
            **{k: v for k, v in body.items() if k != "requests"},
        }

    def experiments(self):
        return [self._public(r) for r in self.objects("experiment")]

    def populations(self, *, run_ids):
        if not isinstance(run_ids, list) or not 1 <= len(run_ids) <= 50:
            raise ValueError("select 1–50 saved run IDs")
        for run in run_ids:
            relative_result_path(run, label="run_id")
        if len(set(run_ids)) != len(run_ids):
            raise ValueError("population run IDs must be unique")
        result, consumed = [], 0
        for run in run_ids:
            require_active_run(self.root, run)
            if checked_result_file(
                self.root, relative_result_path(run + ".jsonl", label="result")
            ).exists():
                with workspace_artifacts(self.root, run) as source:
                    manifest = source.manifest()
                    statistics = RunStatistics.from_records(
                        source.records(latest=False), manifest
                    )
                    facts = run_facts(source, statistics)
                    consumed += source.path.stat().st_size + sum(
                        v[2] for v in source.retained.values()
                    )
                    facts["state"] = "published_results"
            else:
                try:
                    raw = read_bytes(
                        self.root, f"{run}/run_manifest.json", limit=64 * 1024 * 1024
                    )
                except FileNotFoundError:
                    result.append(
                        {
                            "run_id": run,
                            "state": "not_admitted_or_unavailable",
                            "population": None,
                        }
                    )
                    continue
                consumed += len(raw)
                manifest = json.loads(raw)
                facts = {
                    "run_id": run,
                    "state": "missing_results",
                    "population": population(RunStatistics.from_records([], manifest)),
                    "resources": None,
                }
            if consumed > 64 * 1024 * 1024:
                raise ValueError(
                    "population evidence exceeds the bounded 64 MiB profile"
                )
            result.append(facts)
        return {"schema": "diana.experiment-population.v1", "runs": result}

    def prepare_experiment(
        self,
        *,
        name,
        freeze_id,
        variants,
        limits,
        assignment="paired",
        seed=None,
        problem_variable="problem",
        request_id,
    ):
        contracts.text(name, "experiment name")
        contracts.text(problem_variable, "problem variable")
        if assignment not in {"paired", "seeded"} or (
            assignment == "seeded" and not isinstance(seed, str)
        ):
            raise ValueError(
                "assignment must be paired, or seeded with an explicit seed"
            )
        if not isinstance(variants, list) or not 1 <= len(variants) <= 8:
            raise ValueError("experiment requires 1–8 variants")
        frozen = ReviewWorkspace(self.root).frozen(freeze_id, scoring=True)
        cases = frozen["cases"]
        calls = len(cases) * (len(variants) if assignment == "paired" else 1)
        budget(limits, calls=calls)
        if any(
            case["attachments"]
            or ((case.get("task_origin") or {}).get("environment") or {}).get("name")
            for case in cases
        ):
            raise ValueError(
                "Studio text consumer cannot admit media or environment inputs"
            )
        if (
            len(
                {
                    contracts.digest([c["scorer_name"], c["scorer_config"]])
                    for c in cases
                }
            )
            != 1
        ):
            raise ValueError("one experiment requires a single frozen scorer contract")
        by_variant = []
        assignments = (
            {
                case["id"]: int(contracts.digest([seed, freeze_id, case["id"]]), 16)
                % len(variants)
                for case in cases
            }
            if assignment == "seeded"
            else {}
        )
        for index, variant in enumerate(variants):
            manifests = {}
            for case in cases:
                if assignment == "seeded" and assignments[case["id"]] != index:
                    continue
                public_variant = {
                    **variant,
                    "variables": {
                        **variant.get("variables", {}),
                        problem_variable: case["problem"],
                    },
                }
                # The same Studio admission freezes the entire dependency tree.
                selected = self._prepare_variant(public_variant, limits)
                manifests[case["id"]] = selected["manifest"]
            by_variant.append(
                {
                    "name": variant.get("name"),
                    "manifests": manifests,
                    "selection": selected.get("selection") if manifests else None,
                }
            )
        if len({v["name"] for v in by_variant}) != len(variants):
            raise ValueError("variant names must be unique")
        # Complete scorer configuration stays server-side.
        first = cases[0]
        source_contract = {
            "scorer_name": first["scorer_name"],
            "scorer_config": first["scorer_config"],
        }

        def action(db):
            identity = uuid4().hex
            requests, runs = [], []
            for i, variant in enumerate(by_variant):
                if not variant["manifests"]:
                    continue
                providers = {
                    m["content"]["connection"]["content"]["credential_ref"]
                    for m in variant["manifests"].values()
                }
                if len(providers) != 1:
                    raise ValueError("one variant requires one credential reference")
                run_id = f"studio-{identity}-{i}"
                # A paired variant runs every frozen task. Seeded assignments use
                # a materialized subfreeze so Runner still owns task admission.
                selected_freeze = freeze_id
                if assignment == "seeded":
                    subset = {
                        **frozen,
                        "cases": [
                            case for case in cases if case["id"] in variant["manifests"]
                        ],
                    }
                    selected_freeze = contracts.digest(subset)
                    db.execute(
                        "INSERT OR IGNORE INTO freezes VALUES (?,?)",
                        (selected_freeze, contracts.canonical(subset)),
                    )
                request = {
                    "run_id": run_id,
                    "agent_name": "studio_llm",
                    "agent_version": "v1",
                    "agent_config": {
                        "manifests": variant["manifests"],
                        "limits": limits,
                        "api_key": "$" + next(iter(providers)),
                    },
                    "benchmark_name": "review_cases",
                    "benchmark_config": {
                        "results_dir": str(self.root),
                        "freeze_id": selected_freeze,
                    },
                    **source_contract,
                    "task_retries": 0,
                    "max_concurrent": 1,
                    "num_samples": 1,
                    "metadata": {
                        "studio_experiment": identity,
                        "freeze_id": freeze_id,
                        "assignment": assignment,
                    },
                }
                requests.append(request)
                runs.append(
                    {
                        "name": variant["name"],
                        "run_id": run_id,
                        "state": "prepared",
                        "job_id": None,
                        "task_count": len(variant["manifests"]),
                        "manifest_sha256": contracts.digest(variant["manifests"]),
                        "trial_selection": variant["selection"],
                    }
                )
            body = {
                "name": name,
                "freeze_id": freeze_id,
                "limits": limits,
                "assignment": assignment,
                "seed": seed,
                "problem_variable": problem_variable,
                "assignments": assignments,
                "runs": runs,
                "requests": requests,
                "owner": self.actor.subject if self.actor else "local",
            }
            return self._public(self._save_object(db, "experiment", identity, 0, body))

        return self._write(
            request_id,
            {
                "operation": "prepare_experiment",
                "name": name,
                "freeze_id": freeze_id,
                "variants": variants,
                "limits": limits,
                "assignment": assignment,
                "seed": seed,
                "problem_variable": problem_variable,
            },
            action,
        )

    def submit_experiment(self, *, experiment_id, request_id, dashboard):
        payload = {"operation": "submit_experiment", "experiment_id": experiment_id}
        receipt = self.retained_receipt(request_id, payload)
        if receipt is not None:
            return receipt
        directory = self.directory / "experiment-leases"
        directory.mkdir(exist_ok=True)
        contracts.text(experiment_id, "experiment_id")
        if len(experiment_id) != 32 or any(
            c not in "0123456789abcdef" for c in experiment_id
        ):
            raise FileNotFoundError("experiment is unavailable")
        lease = FileLease.acquire(directory / f"{experiment_id}.lock")
        try:
            with self._read() as db:
                revision = self._object(db, "experiment", experiment_id)
            body = revision["content"]
            if self.actor and body["owner"] != self.actor.subject:
                self.actor.require("manage")
            for i, request in enumerate(body["requests"]):
                run = body["runs"][i]
                jobs = {j["run_id"]: j for j in dashboard.list_jobs()}
                existing = jobs.get(run["run_id"])
                if run["state"] == "submitted":
                    continue
                if existing is not None:
                    # The owning JobManager's durable admission is the receipt.
                    job_id = existing["job_id"]
                else:
                    if run["state"] == "submitting":
                        raise ReviewConflict(
                            "Submission outcome is unknown; reconcile the owning JobManager before dispatch"
                        )
                    if not dashboard.resolve_env_ref(
                        request["agent_config"]["api_key"]
                    ):
                        raise ValueError(
                            "connection credential reference is unavailable"
                        )
                    run["state"] = "submitting"
                    with self._read() as db:
                        db.execute("BEGIN IMMEDIATE")
                        revision = self._save_object(
                            db, "experiment", experiment_id, revision["version"], body
                        )
                        db.commit()
                    job = dashboard.create_job(CreateJobRequest(**request))
                    job_id = job.job_id
                run["state"], run["job_id"] = "submitted", job_id
                with self._read() as db:
                    db.execute("BEGIN IMMEDIATE")
                    revision = self._save_object(
                        db, "experiment", experiment_id, revision["version"], body
                    )
                    db.commit()
            return self._write(
                request_id,
                {"operation": "submit_experiment", "experiment_id": experiment_id},
                lambda db: self._public(self._object(db, "experiment", experiment_id)),
            )
        finally:
            lease.close()

    def cancel_experiment(self, *, experiment_id, request_id, dashboard):
        payload = {"operation": "cancel_experiment", "experiment_id": experiment_id}
        receipt = self.retained_receipt(request_id, payload)
        if receipt is not None:
            return receipt
        with self._read() as db:
            experiment = self._object(db, "experiment", experiment_id)["content"]
        if self.actor and experiment["owner"] != self.actor.subject:
            self.actor.require("manage")
        jobs = {job["run_id"]: job for job in dashboard.list_jobs()}
        cancelled = []
        for run in experiment["runs"]:
            job = jobs.get(run["run_id"])
            if job and job["status"] in {"pending", "running"}:
                dashboard.cancel_job(job["job_id"])
                cancelled.append(job["job_id"])
        return self._write(
            request_id,
            payload,
            lambda db: {"experiment_id": experiment_id, "cancel_requested": cancelled},
        )

    def experiment_status(self, *, experiment_id, dashboard):
        with self._read() as db:
            revision = self._object(db, "experiment", experiment_id)
        result = self._public(revision)
        jobs = {j["run_id"]: j for j in dashboard.list_jobs()}
        result["jobs"] = [
            jobs[run["run_id"]] for run in result["runs"] if run["run_id"] in jobs
        ]
        return result

    def comparison_gate(
        self, *, baseline, candidate, minimum_coverage=1.0, maximum_regression=0.0
    ):
        if (
            type(minimum_coverage) not in {float, int}
            or not 0 < minimum_coverage <= 1
            or type(maximum_regression) not in {float, int}
            or not math.isfinite(maximum_regression)
            or maximum_regression < 0
        ):
            raise ValueError("gate coverage/regression thresholds must be bounded")
        from alphadiana.results.review.evidence import rows

        stats, manifests, provenance, references, variants = [], [], [], [], []
        for run in [baseline, candidate]:
            raw, retained = rows(self.root, run)
            references.append(
                {(r["task_id"], r.get("sample_index", 0)): ref for ref, r in retained}
            )
            with workspace_artifacts(self.root, run) as source:
                manifest = source.manifest()
                statistics = RunStatistics.from_records(
                    source.records(latest=False), manifest
                )
                variants.append(run_facts(source, statistics))
            stats.append(statistics)
            manifests.append(manifest)
            provenance.append(
                {"run_id": run, "source_sha256": hashlib.sha256(raw).hexdigest()}
            )
            if rows(self.root, run)[0] != raw:
                raise ReviewConflict("Comparison sources changed during the query")
        fields = [
            "benchmark_name",
            "scorer_name",
            "score_contract",
            "num_samples",
            "memory_scope",
            "samples_independent",
        ]
        if any(manifests[0].get(k) != manifests[1].get(k) for k in fields):
            raise ValueError(
                "comparison requires compatible benchmark/scorer contracts"
            )
        task_contracts = [manifest.get("task_contract") or {} for manifest in manifests]
        if any(
            task_contracts[0].get(key) != task_contracts[1].get(key)
            for key in ("scorer", "environment")
        ):
            raise ValueError(
                "comparison requires compatible saved scorer/environment bindings"
            )
        if any(
            component.get("name") is not None
            and component.get("configuration_state") != "complete"
            for contract in task_contracts
            for component in [
                contract.get("scorer") or {},
                contract.get("environment") or {},
            ]
        ):
            raise ValueError(
                "comparison requires complete saved scorer/environment bindings"
            )
        if manifests[0].get("benchmark_name") == "review_cases":
            freezes = [
                m.get("config_metadata", {})
                .get("benchmark_config", {})
                .get("freeze_id")
                for m in manifests
            ]
            if not freezes[0] or freezes[0] != freezes[1]:
                raise ValueError("comparison requires the same immutable case freeze")
        a, b = (
            {(r["task_id"], r.get("sample_index", 0)): r for r in s.valid}
            for s in stats
        )
        expected = max(s.expected_sample_count for s in stats)
        pairs = sorted(a.keys() & b.keys())
        for key in pairs:
            if contracts.digest(
                [
                    a[key].get("scorer_name"),
                    a[key].get("scorer_config"),
                    a[key].get("problem"),
                    a[key].get("ground_truth"),
                    manifests[0].get("task_metadata_by_id", {}).get(key[0]),
                    a[key].get("task_attachments"),
                ]
            ) != contracts.digest(
                [
                    b[key].get("scorer_name"),
                    b[key].get("scorer_config"),
                    b[key].get("problem"),
                    b[key].get("ground_truth"),
                    manifests[1].get("task_metadata_by_id", {}).get(key[0]),
                    b[key].get("task_attachments"),
                ]
            ):
                raise ValueError("paired source task/scorer inputs differ")
        coverage = len(pairs) / expected if expected else 0
        delta = (
            sum(float(b[k]["score"]) - float(a[k]["score"]) for k in pairs) / len(pairs)
            if pairs
            else None
        )
        declared_coverage = all(
            type(m.get("expected_sample_count")) is int
            and m["expected_sample_count"] > 0
            for m in manifests
        )
        state = (
            "no_data"
            if not pairs
            else "insufficient_coverage"
            if coverage < minimum_coverage or not declared_coverage
            else "fail"
            if delta < -maximum_regression
            else "pass"
        )
        if state == "pass" and any(
            v["campaign"] is not None
            and (
                v["binding_state"] != "verified_recorded_binding"
                or v["campaign"].get("runtime_identity_status") != "available"
            )
            for v in variants
        ):
            state = "incomplete_evidence"
        return {
            "schema": "diana.comparison-gate.v1",
            "state": state,
            "paired": len(pairs),
            "expected": expected,
            "coverage": coverage,
            "coverage_basis": "declared_population"
            if declared_coverage
            else "inferred_from_observed",
            "mean_score_delta": delta,
            "thresholds": {
                "minimum_coverage": minimum_coverage,
                "maximum_regression": maximum_regression,
            },
            "provenance": provenance,
            "variants": variants,
            "per_case": [
                {
                    "task_id": key[0],
                    "sample_index": key[1],
                    "baseline_score": a[key]["score"],
                    "candidate_score": b[key]["score"],
                    "delta": b[key]["score"] - a[key]["score"],
                    "baseline_source": references[0][key],
                    "candidate_source": references[1][key],
                }
                for key in pairs
            ],
            "execution_failures": sum(
                bool(row.get("error"))
                or row["score_status"]
                in {
                    "provider_error",
                    "agent_error",
                    "runtime_error",
                    "preserved_failure",
                }
                for s in stats
                for row in s.results
            ),
            "evaluation_failures": sum(
                row["score_status"] in {"verifier_error", "scorer_error"}
                for s in stats
                for row in s.results
            ),
            "authority": "ancillary_gate",
            "official_results": "unchanged",
        }
