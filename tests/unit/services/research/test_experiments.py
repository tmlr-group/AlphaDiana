"""Frozen Studio assets flow through the real existing JobManager and Runner."""

import json
import time

import pytest

from alphadiana.results.review import ReviewConflict, ReviewWorkspace
from alphadiana.services.evaluation.service import DashboardService
from alphadiana.services.research.experiments import ExperimentWorkspace
from alphadiana.services.research.governance import GovernanceWorkspace


def setup_experiment(tmp_path, url, count=1):
    reviews = ReviewWorkspace(tmp_path)
    members = []
    for i in range(count):
        case = reviews.create_case(
            name=f"Case {i}",
            manual={
                "problem": f"Public task {i}",
                "ground_truth": "Hello world",
                "scorer_name": "exact_match",
                "attachments": {},
            },
            request_id=f"case-{i}",
        )
        members.append({"id": case["id"], "version": case["version"]})
    frozen = reviews.freeze(name="Frozen dataset", members=members, request_id="freeze")
    workspace = ExperimentWorkspace(tmp_path)
    workspace.save_asset(
        asset_id="task",
        expected_version=0,
        content={
            "type": "text",
            "name": "Task",
            "template": "{{problem}}",
            "folder": "",
            "tags": [],
            "references": {},
            "config": {},
        },
        request_id="prompt",
    )
    workspace.save_connection(
        connection_id="local",
        expected_version=0,
        content={
            "name": "Local receiver",
            "base_url": url,
            "model": "fixture",
            "allowed_models": ["fixture"],
            "credential_ref": "FIXTURE_KEY",
            "capabilities": {
                "stream": True,
                "tools": False,
                "structured_output": False,
            },
        },
        request_id="connection",
    )
    variants = [
        {
            "name": name,
            "prompt": {"id": "task", "version": 1},
            "variables": {},
            "skills": [],
            "config": {},
            "connection": {"id": "local", "version": 1},
        }
        for name in ["A", "B"]
    ]
    return workspace, frozen, variants


def test_actual_runner_paired_experiment_and_idempotent_submission(
    tmp_path, receiver, monkeypatch
):
    url, state = receiver
    workspace, frozen, variants = setup_experiment(tmp_path, url)
    monkeypatch.setenv("FIXTURE_KEY", "local-fixture-secret")
    experiment = workspace.prepare_experiment(
        name="Paired",
        freeze_id=frozen["id"],
        variants=variants,
        limits={"max_calls": 2, "max_output_tokens": 128, "deadline_seconds": 10},
        request_id="prepare",
    )
    assert "ground_truth" not in json.dumps(experiment)
    dashboard = DashboardService(tmp_path, tmp_path / "configs")
    try:
        submitted = workspace.submit_experiment(
            experiment_id=experiment["id"], request_id="submit", dashboard=dashboard
        )
        until = time.monotonic() + 30
        while time.monotonic() < until:
            status = workspace.experiment_status(
                experiment_id=experiment["id"], dashboard=dashboard
            )
            if len(status["jobs"]) == 2 and all(
                j["status"] not in {"pending", "running"} for j in status["jobs"]
            ):
                break
            time.sleep(0.05)
        assert all(j["status"] == "completed" for j in status["jobs"]), status
        assert len(state["calls"]) == 2
        assert (
            workspace.submit_experiment(
                experiment_id=experiment["id"], request_id="submit", dashboard=dashboard
            )
            == submitted
        )
        gate = workspace.comparison_gate(
            baseline=submitted["runs"][0]["run_id"],
            candidate=submitted["runs"][1]["run_id"],
        )
        assert (
            gate["state"] == "pass"
            and gate["coverage"] == 1
            and gate["mean_score_delta"] == 0
        )
        for run in submitted["runs"]:
            raw = (tmp_path / f"{run['run_id']}.jsonl").read_text()
            assert "resolved_assets" in raw and "local-fixture-secret" not in raw
        governance = GovernanceWorkspace(
            tmp_path, snapshot_jobs=dashboard.backup_job_snapshot
        )
        run_ids = [run["run_id"] for run in submitted["runs"]]
        for _ in range(100):
            try:
                backup = governance.backup_workspace(
                    run_ids=run_ids, request_id="backup"
                )
                break
            except ValueError as error:
                if "drained" not in str(error):
                    raise
                time.sleep(0.02)
        else:
            pytest.fail("canonical workers did not drain")
        target = tmp_path / "restored"
        GovernanceWorkspace.restore_workspace(tmp_path / backup["path"], target)
        restored_dashboard = DashboardService(target, target / "configs")
        try:
            reopened = ExperimentWorkspace(target)
            retained = reopened.submit_experiment(
                experiment_id=experiment["id"],
                request_id="submit",
                dashboard=restored_dashboard,
            )
            assert retained == submitted
            assert len(restored_dashboard.list_jobs()) == 2
            assert len(state["calls"]) == 2
            assert (
                reopened.comparison_gate(baseline=run_ids[0], candidate=run_ids[1])
                == gate
            )
            for run_id in run_ids:
                assert (target / f"{run_id}.jsonl").read_bytes() == (
                    tmp_path / f"{run_id}.jsonl"
                ).read_bytes()
                before = sorted(
                    (tmp_path / run_id / "attempt_admissions").glob("*.json")
                )
                after = sorted((target / run_id / "attempt_admissions").glob("*.json"))
                assert before and [p.name for p in after] == [p.name for p in before]
                assert [p.read_bytes() for p in after] == [
                    p.read_bytes() for p in before
                ]
        finally:
            restored_dashboard.close()
    finally:
        dashboard.close()


def test_seeded_assignment_is_frozen_and_reproducible(tmp_path, receiver):
    url, _ = receiver
    workspace, frozen, variants = setup_experiment(tmp_path, url, count=8)
    arguments = {
        "name": "Seeded",
        "freeze_id": frozen["id"],
        "variants": variants,
        "limits": {"max_calls": 8, "max_output_tokens": 128, "deadline_seconds": 10},
        "assignment": "seeded",
        "seed": "fixed-seed",
    }
    first = workspace.prepare_experiment(**arguments, request_id="first")
    second = workspace.prepare_experiment(**arguments, request_id="second")
    assert first["assignments"] == second["assignments"]
    assert sum(run["task_count"] for run in first["runs"]) == 8
    assert all(run["state"] == "prepared" for run in first["runs"])


def test_submitting_without_owner_receipt_blocks_blind_dispatch(
    tmp_path, receiver, monkeypatch
):
    url, state = receiver
    workspace, frozen, variants = setup_experiment(tmp_path, url)
    monkeypatch.setenv("FIXTURE_KEY", "local-fixture-secret")
    experiment = workspace.prepare_experiment(
        name="Interrupted",
        freeze_id=frozen["id"],
        variants=variants,
        limits={"max_calls": 2, "max_output_tokens": 128, "deadline_seconds": 10},
        request_id="prepare",
    )
    with workspace._read() as db:
        revision = workspace._object(db, "experiment", experiment["id"])
        revision["content"]["runs"][0]["state"] = "submitting"
        workspace._save_object(
            db, "experiment", experiment["id"], revision["version"], revision["content"]
        )
        db.commit()
    dashboard = DashboardService(tmp_path, tmp_path / "configs")
    try:
        with pytest.raises(ReviewConflict, match="unknown"):
            workspace.submit_experiment(
                experiment_id=experiment["id"], request_id="submit", dashboard=dashboard
            )
        assert not state["calls"]
    finally:
        dashboard.close()
