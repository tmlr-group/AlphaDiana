"""Immutable USD estimates over canonical, deduplicated physical requests."""

from __future__ import annotations

import math
from decimal import Decimal

from alphadiana.analysis.workflow import WorkflowMetrics
from alphadiana.results.review import contracts
from alphadiana.results.review.storage import WorkspaceStore
from alphadiana.services.research.evidence import workspace_artifacts

CATEGORIES = ("input", "output", "cache_read", "cache_write")


def usd(value):
    return format(value.normalize(), "f")


def estimate_request(request, entry):
    counts = {
        "input": request.get("input_tokens"),
        "output": request.get("output_tokens"),
        "cache_read": request.get("cache_read_tokens"),
        "cache_write": request.get("cache_write_tokens"),
    }
    if any(
        type(counts[key]) is not int or counts[key] < 0 for key in ("input", "output")
    ):
        return {"state": "unavailable", "reason": "missing_usage", "usd": None}
    if any(counts[key] is None for key in ("cache_read", "cache_write")):
        rates = entry["usd_per_million"]
        if len({rates[k] for k in ("input", "cache_read", "cache_write")}) != 1:
            return {
                "state": "unavailable",
                "reason": "missing_cache_breakdown",
                "usd": None,
            }
        known_cache = [
            counts[key]
            for key in ("cache_read", "cache_write")
            if counts[key] is not None
        ]
        if (
            any(type(value) is not int or value < 0 for value in known_cache)
            or sum(known_cache) > counts["input"]
        ):
            return {
                "state": "unavailable",
                "reason": "invalid_cache_usage",
                "usd": None,
            }
        incoming = (
            Decimal(counts["input"]) * Decimal(str(rates["input"])) / Decimal(1000000)
        )
        outgoing = (
            Decimal(counts["output"]) * Decimal(str(rates["output"])) / Decimal(1000000)
        )
        return {
            "state": "estimated",
            "usd": usd(incoming + outgoing),
            "parts_usd": {
                "input_including_cache": usd(incoming),
                "output": usd(outgoing),
            },
            "counts": counts,
            "cache_breakdown": "unavailable; identical admitted input rates",
            "input_convention": "includes_cache",
        }
    if any(type(counts[k]) is not int or counts[k] < 0 for k in CATEGORIES):
        return {"state": "unavailable", "reason": "invalid_cache_usage", "usd": None}
    if counts["cache_read"] + counts["cache_write"] > counts["input"]:
        return {"state": "unavailable", "reason": "cache_exceeds_input", "usd": None}
    billable = {
        **counts,
        "input": counts["input"] - counts["cache_read"] - counts["cache_write"],
    }
    parts = {
        key: usd(
            Decimal(billable[key])
            * Decimal(str(entry["usd_per_million"][key]))
            / Decimal(1000000)
        )
        for key in CATEGORIES
    }
    return {
        "state": "estimated",
        "usd": usd(sum(Decimal(v) for v in parts.values())),
        "parts_usd": parts,
        "counts": counts,
        "input_convention": "includes_cache",
    }


class PriceWorkspace(WorkspaceStore):
    def catalogs(self):
        return self.objects("price_catalog")

    def save_catalog(self, *, catalog_id, expected_version, content, request_id):
        if (
            not isinstance(content, dict)
            or set(content) != {"name", "currency", "as_of", "source", "models"}
            or content["currency"] != "USD"
        ):
            raise ValueError(
                "Price catalogs require explicit USD, date, provenance and model entries"
            )
        for key in ("name", "as_of", "source"):
            contracts.text(content[key], key)
        from datetime import date

        date.fromisoformat(content["as_of"])
        entries = content["models"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= 1000:
            raise ValueError("Price catalogs require 1–1000 exact model entries")
        models = []
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {
                "model",
                "provider",
                "usd_per_million",
            }:
                raise ValueError("Prices require model and provider identity")
            for key in ("model", "provider"):
                contracts.text(entry[key], key)
            rates = entry["usd_per_million"]
            if (
                not isinstance(rates, dict)
                or set(rates) != set(CATEGORIES)
                or any(
                    type(v) not in {int, float} or not math.isfinite(v) or v < 0
                    for v in rates.values()
                )
            ):
                raise ValueError(
                    "Prices require finite nonnegative input/output/cache rates"
                )
            models.append(entry["model"])
        if len(models) != len(set(models)):
            raise ValueError(
                "Catalog model IDs must be unique and provider-qualified when ambiguous"
            )
        return self._write(
            request_id,
            {
                "operation": "pricing.save",
                "id": catalog_id,
                "expected_version": expected_version,
                "content": content,
            },
            lambda db: self._save_object(
                db, "price_catalog", catalog_id, expected_version, content
            ),
        )

    def estimate(self, *, run_ids, catalog_id, version):
        if (
            not isinstance(run_ids, list)
            or not 1 <= len(run_ids) <= 50
            or len(run_ids) != len(set(run_ids))
        ):
            raise ValueError("Price reports require 1–50 distinct runs")
        with self._read() as db:
            catalog = self._object(db, "price_catalog", catalog_id, version)
        models = {row["model"]: row for row in catalog["content"]["models"]}
        result, sources, reported = [], [], []
        identities = {}
        for run in run_ids:
            with workspace_artifacts(self.root, run) as artifacts:
                facts = WorkflowMetrics().measure([artifacts])
                sources.append({"run_id": run, "sha256": artifacts.result_digest()})
            reported.extend(
                {
                    "run_id": run,
                    "task_id": row["task_id"],
                    "attempt_id": row["attempt_id"],
                    "provider_reported_usd": row["cost_usd"],
                    "provenance": row["cost_provenance"],
                }
                for row in facts.tables["attempts"]
            )
            for request in facts.tables["requests"]:
                owner = (
                    request.get("execution_id")
                    or request.get("attempt_id")
                    or ("source:" + sources[-1]["sha256"])
                )
                key = (owner, request["call_id"])
                accounting = {
                    k: request.get(k)
                    for k in (
                        "model",
                        "input_tokens",
                        "output_tokens",
                        "cache_read_tokens",
                        "cache_write_tokens",
                    )
                }
                if key in identities:
                    if identities[key] != accounting:
                        raise ValueError("Conflicting physical request identity")
                    continue
                identities[key] = accounting
                entry = models.get(request.get("model"))
                value = (
                    estimate_request(request, entry)
                    if entry
                    else {
                        "state": "unavailable",
                        "reason": "model_not_in_catalog",
                        "usd": None,
                    }
                )
                result.append(
                    {
                        "run_id": run,
                        "task_id": request["task_id"],
                        "execution_id": request.get("execution_id"),
                        "attempt_id": request.get("attempt_id"),
                        "call_id": request["call_id"],
                        "model": request.get("model"),
                        **value,
                    }
                )
        known = [Decimal(row["usd"]) for row in result if row["usd"] is not None]
        return {
            "schema": "diana.price-report.v1",
            "catalog": catalog,
            "sources": sources,
            "requests": result,
            "provider_reported_attempts": reported,
            "physical_requests": len(result),
            "estimated_requests": len(known),
            "missing_requests": len(result) - len(known),
            "observed_estimate_usd": usd(sum(known)) if known else None,
            "total_estimate_usd": usd(sum(known))
            if result and len(known) == len(result)
            else None,
            "coverage": "canonical_saved_physical_requests; absent_capture_is_unknown",
            "currency": "USD",
        }

    def freeze_report(self, *, run_ids, catalog_id, version, request_id):
        report = self.estimate(run_ids=run_ids, catalog_id=catalog_id, version=version)
        identity = contracts.digest(report)

        def action(db):
            if not db.execute(
                "SELECT 1 FROM objects WHERE kind='price_report' AND id=?", (identity,)
            ).fetchone():
                self._save_object(db, "price_report", identity, 0, report)
            return self._object(db, "price_report", identity)

        return self._write(
            request_id,
            {"operation": "pricing.freeze", "report_sha256": identity},
            action,
        )

    def report(self, *, report_id):
        with self._read() as db:
            return self._object(db, "price_report", report_id)
