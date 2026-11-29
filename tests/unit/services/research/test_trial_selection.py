"""A selected completed trial hands immutable assets to the ordinary Runner."""

import json
import time
from contextlib import closing

import pytest

from alphadiana.results.review import ReviewConflict, ReviewWorkspace
from alphadiana.services.evaluation.service import DashboardService
from alphadiana.services.research.executions import NativeExecutions
from alphadiana.services.research.experiments import ExperimentWorkspace
from alphadiana.services.research.studio import StudioWorkspace


def asset(template, references=None):
    return {
        "type": "text",
        "name": "Trial prompt",
        "folder": "",
        "tags": [],
        "template": template,
        "references": references or {},
        "config": {},
    }


def setup(root, url):
    studio = StudioWorkspace(root)
    studio.save_asset(
        asset_id="base",
        expected_version=0,
        content=asset("Original prefix"),
        request_id="base",
    )
    studio.label_asset(
        kind="prompt",
        asset_id="base",
        label="production",
        version=1,
        expected_version=0,
        request_id="label",
    )
    studio.save_asset(
        asset_id="task",
        expected_version=0,
        content=asset(
            "{{>base}} {{question}}", {"base": {"id": "base", "label": "production"}}
        ),
        request_id="task",
    )
    studio.save_connection(
        connection_id="fixture",
        expected_version=0,
        content={
            "name": "Receiver",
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
    trial = studio.prepare_trial(
        name="Tested variant",
        variants=[
            {
                "name": "chosen",
                "prompt": {"id": "task", "version": 1},
                "connection": {"id": "fixture", "version": 1},
                "variables": {"question": "Trial input"},
                "skills": [],
                "config": {},
            }
        ],
        limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 10},
        request_id="prepare",
    )
    return studio, trial


def completed(runtime, identity):
    until = time.monotonic() + 20
    while time.monotonic() < until:
        state = runtime.get_execution(execution_id=identity)
        if state["status"] not in {"prepared", "queued", "running"}:
            return state
        time.sleep(0.02)
    pytest.fail("Trial did not complete")


def test_selected_trial_freezes_nested_labels_and_hands_off_actual_runner(
    tmp_path, receiver, monkeypatch
):
    url, received = receiver
    studio, trial = setup(tmp_path, url)
    selection_args = {
        "trial_id": trial["id"],
        "variant_name": "chosen",
        "selection_id": "chosen",
        "expected_version": 0,
        "request_id": "select",
    }
    with pytest.raises(ReviewConflict, match="completed"):
        studio.select_trial_variant(**selection_args)
    with closing(
        NativeExecutions(tmp_path, resolve_credential=lambda _: "fixture-secret")
    ) as runtime:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        assert completed(runtime, trial["id"])["status"] == "completed"
    selected = studio.select_trial_variant(**selection_args)
    assert studio.select_trial_variant(**selection_args) == selected
    assert (
        selected["content"]["manifest_sha256"]
        == trial["variants"][0]["manifest"]["sha256"]
    )
    studio.save_asset(
        asset_id="base",
        expected_version=1,
        content=asset("Moved prefix"),
        request_id="move",
    )
    studio.label_asset(
        kind="prompt",
        asset_id="base",
        label="production",
        version=2,
        expected_version=1,
        request_id="move-label",
    )
    reviews = ReviewWorkspace(tmp_path)
    case = reviews.create_case(
        name="Full case",
        manual={
            "problem": "New case input",
            "ground_truth": "Hello world",
            "scorer_name": "exact_match",
            "attachments": {},
        },
        request_id="case",
    )
    freeze = reviews.freeze(
        name="Fixed inputs",
        members=[{"id": case["id"], "version": 1}],
        request_id="freeze",
    )
    monkeypatch.setenv("FIXTURE_KEY", "fixture-secret")
    experiments = ExperimentWorkspace(tmp_path)
    prepared = experiments.prepare_experiment(
        name="From trial",
        freeze_id=freeze["id"],
        variants=[
            {
                "name": "Chosen",
                "selection": {"id": "chosen", "version": 1},
                "variables": {},
            }
        ],
        problem_variable="question",
        limits=trial["limits"],
        request_id="handoff",
    )
    assert prepared["runs"][0]["trial_selection"]["sha256"] == selected["sha256"]
    dashboard = DashboardService(tmp_path, tmp_path / "configs")
    try:
        experiments.submit_experiment(
            experiment_id=prepared["id"], request_id="submit", dashboard=dashboard
        )
        until = time.monotonic() + 20
        while time.monotonic() < until:
            status = experiments.experiment_status(
                experiment_id=prepared["id"], dashboard=dashboard
            )
            if status["jobs"] and all(
                j["status"] not in {"pending", "running"} for j in status["jobs"]
            ):
                break
            time.sleep(0.03)
        assert status["jobs"][0]["status"] == "completed", status
    finally:
        dashboard.close()
    assert len(received["calls"]) == 2
    assert (
        received["calls"][0]["messages"][0]["content"] == "Original prefix Trial input"
    )
    assert (
        received["calls"][1]["messages"][0]["content"]
        == "Original prefix New case input"
    )
    rows = [
        json.loads(line)
        for line in (tmp_path / (prepared["runs"][0]["run_id"] + ".jsonl"))
        .read_text()
        .splitlines()
    ]
    assert rows[0]["score"] == 1 and rows[0]["correct"] is True
    from alphadiana.services.research.monitoring import MonitoringWorkspace, empty_query

    metric = MonitoringWorkspace(tmp_path).query_metrics(
        query=empty_query(run_ids=[prepared["runs"][0]["run_id"]])
    )
    fact = metric["sources"][0]
    assert fact["related_cases"][0]["id"] == case["id"]
    assert fact["related_experiments"][0]["id"] == prepared["id"]
    assert (
        StudioWorkspace(tmp_path).trial_selections()[0]["sha256"] == selected["sha256"]
    )
    assert "fixture-secret" not in json.dumps(selected)


def test_saved_selection_rejects_unknown_variant_and_cas_conflicts(tmp_path, receiver):
    url, _ = receiver
    studio, trial = setup(tmp_path, url)
    with closing(
        NativeExecutions(tmp_path, resolve_credential=lambda _: "fixture")
    ) as runtime:
        runtime.start_execution(execution_id=trial["id"], request_id="start")
        assert completed(runtime, trial["id"])["status"] == "completed"
    args = {
        "trial_id": trial["id"],
        "variant_name": "chosen",
        "selection_id": "chosen",
        "expected_version": 0,
        "request_id": "select",
    }
    with pytest.raises(ValueError, match="Choose one"):
        studio.select_trial_variant(**{**args, "variant_name": "missing"})
    selected = studio.select_trial_variant(**args)
    with pytest.raises(ReviewConflict):
        studio.select_trial_variant(**{**args, "request_id": "concurrent"})
    assert studio.trial_selections()[0] == selected
