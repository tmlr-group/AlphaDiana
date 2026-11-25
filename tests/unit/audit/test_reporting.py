"""A good original score must not hide an unfinished or failed audit."""

from types import SimpleNamespace


def test_audit_summary_preserves_failure_outcomes():
    from alphadiana.audit.reporting import summarize_audits

    rows = [
        {
            "task_id": "a",
            "metadata": {
                "audit": {"finished": True, "outcome": "no_finding", "reason": "scoped"}
            },
        },
        {
            "task_id": "b",
            "metadata": {
                "audit": {
                    "finished": True,
                    "outcome": "invalid_run",
                    "reason": "environment",
                }
            },
        },
        {"task_id": "c", "metadata": {}},
    ]
    report = summarize_audits(rows)
    assert report["counts"] == {"no_finding": 1, "invalid_run": 1, "missing": 1}
    assert report["incomplete"] is True
    assert report["records"][1]["reason"] == "environment"


def test_single_rollout_surfaces_audit_separately_from_original_score(tmp_path):
    from alphadiana.workflows.config.experiment_config import ExperimentConfig
    from alphadiana.workflows.single_rollout import _record_payload

    config = ExperimentConfig("pi", "v1", "custom", "numeric", output_dir=str(tmp_path))
    runner = SimpleNamespace(
        result_store=SimpleNamespace(
            path=tmp_path / "r.jsonl", manifest_path=tmp_path / "manifest.json"
        )
    )
    audit = {"finished": True, "outcome": "inconclusive", "reason": "budget_exhausted"}
    payload = _record_payload(
        config, runner, "t", {"score": 1, "correct": True, "metadata": {"audit": audit}}
    )
    assert payload["audit"] == audit
    assert payload["score"] == 1
