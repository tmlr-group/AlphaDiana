"""Canonical campaign runs reopen through native comparison without dispatch."""

import json

import pytest

from alphadiana.analysis import Campaigns
from alphadiana.analysis.pipeline import Analyzer
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import AgentRegistry
from alphadiana.results.review.evidence import ReviewConflict
from alphadiana.results.store import ResultStore
from alphadiana.services.research.service import ResearchService
from alphadiana.workflows.campaign import plan_campaign


@pytest.fixture
def campaign(tmp_path, monkeypatch):
    calls = []

    class Fixture(Agent):
        def setup(self, config):
            self.software = config["software_version"]

        def execution_identity(self):
            return {
                "image": "fixture-runtime-" + self.software,
                "version": self.software,
            }

        def solve(self, task, sandbox=None):
            calls.append((self.software, task.task_id))
            return AgentResponse(
                answer="2",
                raw_output="2",
                wall_time_sec=0.25,
                token_usage={"completion_tokens": 0},
                metadata={
                    "opencode_installation": {
                        "requested_version": self.software,
                        "actual_version": self.software,
                    }
                },
            )

        def teardown(self):
            pass

    monkeypatch.setitem(AgentRegistry._registry, "native_campaign_fixture", Fixture)
    root = tmp_path / "results"
    plan = plan_campaign(
        {
            "schema_version": 1,
            "campaign_id": "native-comparison",
            "max_concurrent_attempts": 2,
            "defaults": {
                "data": {
                    "name": "custom",
                    "config": {
                        "problems": [{"id": "task", "problem": "1+1?", "answer": "2"}]
                    },
                },
                "scorer": {"name": "numeric"},
                "output_dir": str(root),
                "num_samples": 3,
                "max_concurrent": 2,
                "strict_report": True,
            },
            "variants": [
                {
                    "agent": {
                        "name": "native_campaign_fixture",
                        "version": version,
                        "config": {"software_version": version},
                    }
                }
                for version in ("v1", "v2")
            ],
        }
    )
    assert all(summary.valid_scored == 3 for summary in plan.run())
    yield root, plan, calls


def test_campaign_comparison_keeps_versions_populations_and_known_zero(campaign):
    root, plan, calls = campaign
    service = ResearchService(root)
    run_ids = [run.run_id for run in plan.runs]
    try:
        compared = service.execute(
            "experiment.compare", {"baseline": run_ids[0], "candidate": run_ids[1]}
        )
        assert compared["state"] == "pass" and compared["paired"] == 3
        assert len({v["campaign"]["variant_id"] for v in compared["variants"]}) == 2
        for variant, version in zip(compared["variants"], ["v1", "v2"]):
            assert variant["binding_state"] == "verified_recorded_binding"
            assert {o["actual_version"] for o in variant["observed_software"]} == {
                version
            }
            counts = variant["population"]
            assert (
                counts["planned_samples"]
                == counts["attempted_samples"]
                == counts["completed_samples"]
                == counts["valid_scored_samples"]
                == 3
            )
            assert variant["resources"]["output_tokens"]["value"] == 0
            assert variant["resources"]["seconds"]["value"] == 0.75
        reopened = service.execute("experiment.population", {"run_ids": run_ids})
        assert [r["population"] for r in reopened["runs"]] == [
            v["population"] for v in compared["variants"]
        ]
        analyzed = Analyzer(plan.artifacts(), plugins=[Campaigns()]).compute()
        assert (
            analyzed["analyses"]["campaigns"]["tables"]["variants"]
            == compared["variants"]
        )
        assert len(calls) == 6
        assert all(summary.valid_scored == 3 for summary in plan.run())
        assert (
            service.execute(
                "experiment.compare", {"baseline": run_ids[0], "candidate": run_ids[1]}
            )
            == compared
        )
        assert len(calls) == 6
    finally:
        service.close()


def test_missing_or_changed_binding_prevents_passing_gate(campaign):
    root, plan, _ = campaign
    service = ResearchService(root)
    a, b = [run.run_id for run in plan.runs]
    binding = root / b / "campaign_binding.json"
    original = binding.read_bytes()
    try:
        binding.unlink()
        incomplete = service.execute(
            "experiment.compare", {"baseline": a, "candidate": b}
        )
        assert incomplete["state"] == "incomplete_evidence"
        assert incomplete["variants"][1]["population"]["valid_scored_samples"] == 3
        changed = json.loads(original)
        changed["variant_id"] = "different"
        binding.write_text(json.dumps(changed))
        with pytest.raises(ReviewConflict, match="campaign binding"):
            service.execute("experiment.compare", {"baseline": a, "candidate": b})
    finally:
        service.close()


def test_missing_results_keep_declared_population_and_unknown_setup(campaign):
    root, plan, _ = campaign
    service = ResearchService(root)
    run_id = plan.runs[1].run_id
    (root / (run_id + ".jsonl")).unlink()
    try:
        result = service.execute(
            "experiment.population", {"run_ids": [run_id, "not-admitted"]}
        )["runs"]
        assert result[0]["state"] == "missing_results"
        assert result[0]["population"]["planned_samples"] == 3
        assert result[0]["population"]["valid_scored_samples"] == 0
        assert result[0]["population"]["missing_samples"] == 3
        assert result[1]["population"] is None
    finally:
        service.close()


def test_failed_attempt_remains_a_terminal_outcome_without_a_valid_score(campaign):
    root, plan, calls = campaign
    a, b = [run.run_id for run in plan.runs]
    ResultStore(str(root), b).append_error(
        BenchmarkTask("task", "1+1?", "2"),
        error={"error": "Fixture provider failed", "error_type": "ProviderError"},
        sample_index=0,
    )
    service = ResearchService(root)
    try:
        compared = service.execute(
            "experiment.compare", {"baseline": a, "candidate": b}
        )
        assert compared["state"] == "insufficient_coverage"
        assert compared["execution_failures"] == 1
        counts = compared["variants"][1]["population"]
        assert counts["attempted_samples"] == counts["completed_samples"] == 3
        assert counts["valid_scored_samples"] == 2
        assert counts["published_attempt_records"] == 4
        assert counts["score_statuses"]["provider_error"] == 1
        assert len(calls) == 6
    finally:
        service.close()


def test_missing_resource_evidence_preserves_valid_scores_and_honest_coverage(
    campaign, monkeypatch
):
    root, plan, _ = campaign
    from alphadiana.analysis import campaigns as campaign_facts

    original = campaign_facts.measured_usage

    def unavailable(source, record):
        if record.get("sample_index") == 0:
            raise FileNotFoundError("fixture usage sidecar expired")
        return original(source, record)

    monkeypatch.setattr(campaign_facts, "measured_usage", unavailable)
    service = ResearchService(root)
    try:
        a, b = [run.run_id for run in plan.runs]
        compared = service.execute(
            "experiment.compare", {"baseline": a, "candidate": b}
        )
        assert compared["state"] == "pass"
        for variant in compared["variants"]:
            assert variant["population"]["valid_scored_samples"] == 3
            assert variant["resources"]["output_tokens"] == {
                "value": None,
                "partial_sum": 0,
                "observed_samples": 2,
                "total_samples": 3,
            }
            assert (
                variant["resources"]["usage_errors"][0]["error_type"]
                == "FileNotFoundError"
            )
    finally:
        service.close()


def test_approved_baseline_binds_the_campaign_receipt_bytes(campaign):
    root, plan, _ = campaign
    a, b = [run.run_id for run in plan.runs]
    service = ResearchService(root)
    try:
        policy = service.execute(
            "gate.save",
            {
                "policy_id": "campaign",
                "expected_version": 0,
                "content": {
                    "schema": "diana.gate-policy.v1",
                    "name": "Campaign",
                    "minimum_coverage": 1,
                    "maximum_regression": 0,
                    "critical_cases": [],
                    "require_approved_baseline": True,
                },
                "request_id": "policy",
            },
        )
        approval = service.execute(
            "baseline.approve",
            {
                "baseline_id": "campaign",
                "expected_version": 0,
                "run_id": a,
                "request_id": "approve",
            },
        )
        assert approval["content"]["campaign_binding_sha256"]
        arguments = {
            "policy": {"id": policy["id"], "version": 1},
            "baseline": a,
            "candidate": b,
            "approved_baseline": {"id": approval["id"], "version": 1},
        }
        assert service.execute("gate.evaluate", arguments)["exit_code"] == 0
        path = root / a / "campaign_binding.json"
        receipt = json.loads(path.read_text())
        receipt["task_content_digest"] = "sha256:" + "f" * 64
        path.write_text(json.dumps(receipt))
        stale = service.execute("gate.evaluate", arguments)
        assert stale["state"] == "stale_baseline" and stale["exit_code"] == 2
    finally:
        service.close()
