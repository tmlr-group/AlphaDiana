"""Managed scores reuse typed rubrics and the strict measurement projection."""

import json
import time

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.measurement.calibration import (
    CalibrationManifest,
    CalibrationSample,
    request_digest,
)
from alphadiana.results.review import ReviewWorkspace
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult
from alphadiana.services.research.evaluators import EvaluatorWorkspace
from alphadiana.services.research.executions import NativeExecutions


@pytest.fixture
def setup_rule(tmp_path, receiver):
    url, state = receiver
    store = ResultStore(str(tmp_path), "saved")
    store.append(
        BenchmarkTask("task", "Public task", "PRIVATE-GOLD"),
        AgentResponse(
            answer="Output",
            raw_output="Output",
            trajectory=[
                {
                    "role": "assistant",
                    "content": {"text": "Output", "gold": "NESTED-GOLD"},
                }
            ],
        ),
        ScoreResult(False, 0, "PRIVATE-GOLD", "Output"),
    )
    rubric = ReviewWorkspace(tmp_path).put_rubric(
        definition={
            "name": "Completeness",
            "version": "1",
            "dimensions": [
                {
                    "name": "complete",
                    "type": "boolean",
                    "description": "Nonempty public answer",
                }
            ],
        },
        request_id="rubric",
    )
    workspace = EvaluatorWorkspace(tmp_path)
    workspace.save_connection(
        connection_id="local",
        expected_version=0,
        content={
            "name": "Local",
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
    definition = {
        "name": "Complete",
        "kind": "builtin",
        "input_scope": "observation",
        "rubric_id": rubric["id"],
        "dimension": "complete",
        "protocol": {
            "dataset_revision": "a" * 40,
            "answer_type": "exactMatch",
            "scope": "development",
        },
        "program": {"operator": "nonempty", "argument": None},
        "connection": None,
    }
    rule = {
        "name": "Selected samples",
        "evaluator": {"id": "completeness", "version": 1},
        "run_ids": ["saved"],
        "filters": {},
        "sampling": {"rate": 1, "seed": "fixed"},
        "limit": 10,
        "max_calls": 1,
        "enabled": True,
    }
    return workspace, definition, rule, state


def save_rule(workspace, definition, rule):
    workspace.save_evaluator(
        evaluator_id="completeness",
        expected_version=0,
        content=definition,
        request_id="definition",
    )
    workspace.save_rule(
        rule_id="samples", expected_version=0, content=rule, request_id="rule"
    )


def test_builtin_scores_are_typed_source_bound_and_reused(setup_rule):
    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    original = (workspace.root / "saved.jsonl").read_bytes()
    preview = workspace.preview_rule(rule_id="samples", version=1)
    assert preview["selected"] == 1 and preview["new_provider_calls"] == 0
    result = workspace.run_rule(rule_id="samples", version=1, request_id="run")
    score = result["evaluations"][0]["content"]
    assert score["score"] == {"state": "present", "value": True}
    assert score["source"] == preview["sources"][0] and score["request_digest"]
    assert "PRIVATE-GOLD" not in json.dumps(result) and "NESTED-GOLD" not in json.dumps(
        result
    )
    repeated = workspace.run_rule(
        rule_id="samples", version=1, mode="live", request_id="run-live"
    )
    assert repeated["evaluations"][0]["id"] == result["evaluations"][0]["id"]
    assert repeated["preview"]["cached"] == 1 and not state["calls"]
    assert (workspace.root / "saved.jsonl").read_bytes() == original


def test_saved_evaluator_scores_feed_monitoring_without_new_calls(setup_rule):
    from alphadiana.services.research.monitoring import MonitoringWorkspace, empty_query

    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    workspace.run_rule(rule_id="samples", version=1, request_id="run")
    query = {
        **empty_query("evaluator_scores", "value"),
        "rubric_id": definition["rubric_id"],
        "dimension": definition["dimension"],
        "time_basis": "recorded",
        "breakdown": "evaluator",
    }
    metrics = MonitoringWorkspace(workspace.root).query_metrics(query=query)
    assert metrics["values"][0]["value"] == 1
    assert metrics["sources"][0]["source"] == workspace.scores()[0]["content"]["source"]
    assert metrics["sources"][0]["definition"]["version"] == 1
    assert metrics["state"] == "complete" and not state["calls"]


def test_equal_definition_content_does_not_alias_a_distinct_version(setup_rule):
    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    first = workspace.run_rule(rule_id="samples", version=1, request_id="first")
    workspace.save_evaluator(
        evaluator_id="completeness",
        expected_version=1,
        content=definition,
        request_id="definition-v2",
    )
    workspace.save_rule(
        rule_id="samples",
        expected_version=1,
        content={**rule, "evaluator": {"id": "completeness", "version": 2}},
        request_id="rule-v2",
    )
    second = workspace.run_rule(rule_id="samples", version=2, request_id="second")
    assert first["evaluations"][0]["id"] != second["evaluations"][0]["id"]
    assert second["evaluations"][0]["content"]["definition"]["version"] == 2
    assert not state["calls"]


def test_llm_evaluator_uses_core_and_preserves_invalid_or_typed_output(setup_rule):
    workspace, definition, rule, state = setup_rule
    definition.update(
        kind="llm",
        program="Assess whether the solver answer is nonempty.",
        connection={"id": "local", "version": 1},
    )
    save_rule(workspace, definition, rule)
    state["reply"] = '{"state":"present","value":true}'
    prepared = workspace.run_rule(
        rule_id="samples",
        version=1,
        limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 10},
        request_id="prepare",
    )
    runtime = NativeExecutions(
        workspace.root, resolve_credential=lambda _: "local-fixture-secret"
    )
    try:
        runtime.start_execution(
            execution_id=prepared["execution"]["id"], request_id="start"
        )
        until = time.monotonic() + 10
        while time.monotonic() < until:
            execution = runtime.get_execution(execution_id=prepared["execution"]["id"])
            if execution["status"] not in {"prepared", "queued", "running"}:
                break
            time.sleep(0.02)
        assert execution["status"] == "completed", execution.get("error")
        assert workspace.scores()[0]["content"]["score"] == {
            "state": "present",
            "value": True,
        }
        assert len(state["calls"]) == 1
        assert "PRIVATE-GOLD" not in json.dumps(state["calls"])
        cached = workspace.run_rule(rule_id="samples", version=1, request_id="reuse")
        assert cached["execution"] is None and len(state["calls"]) == 1
    finally:
        runtime.close()


def test_scope_sampling_budget_and_unadmitted_host_code(setup_rule):
    workspace, definition, rule, _ = setup_rule
    definition["program"] = {
        "operator": "python",
        "argument": 'open("/tmp/unsafe","w")',
    }
    with pytest.raises(ValueError, match="sandbox"):
        workspace.save_evaluator(
            evaluator_id="bad", expected_version=0, content=definition, request_id="bad"
        )
    definition["program"] = {"operator": "nonempty", "argument": None}
    save_rule(workspace, definition, rule)
    source = workspace.preview_rule(rule_id="samples", version=1)["sources"][0]
    single = workspace._input(source, definition)
    trajectory = workspace._input(source, {**definition, "input_scope": "trajectory"})
    assert not single.solver_trajectory and trajectory.solver_trajectory
    assert request_digest(single) != request_digest(trajectory)
    rule["sampling"]["rate"] = 0
    workspace.save_rule(
        rule_id="none", expected_version=0, content=rule, request_id="none"
    )
    assert workspace.preview_rule(rule_id="none", version=1)["selected"] == 0


def test_calibration_reuses_frozen_manifest_and_rejects_cross_split_items(setup_rule):
    workspace, definition, rule, _ = setup_rule
    definition["protocol"]["scope"] = "calibration"
    save_rule(workspace, definition, rule)
    source = workspace.preview_rule(rule_id="samples", version=1)["sources"][0]
    request = workspace._input(source, definition)
    sample = CalibrationSample(
        request.sample_id,
        request.item_id,
        request_digest(request),
        True,
        "normalized_exact",
    )
    manifest = CalibrationManifest("a" * 40, (sample,), ())
    with pytest.raises(ValueError, match="overlap"):
        CalibrationManifest(
            "a" * 40,
            (sample,),
            (
                CalibrationSample(
                    "other", request.item_id, "b" * 64, False, "normalized_exact"
                ),
            ),
        )
    with pytest.raises(ValueError, match="CalibrationManifest"):
        workspace.run_rule(rule_id="samples", version=1, request_id="missing")
    saved = workspace.save_calibration(
        manifest=manifest.to_dict(), request_id="calibration"
    )
    result = workspace.run_rule(
        rule_id="samples",
        version=1,
        calibration_id=saved["id"],
        request_id="calibrated",
    )
    assert result["evaluations"][0]["content"]["score"]["value"] is True


def lifecycle(workspace):
    from alphadiana.services.research.evaluation_lifecycle import EvaluationLifecycle

    runtime = NativeExecutions(
        workspace.root, resolve_credential=lambda _: "fixture-key"
    )
    return EvaluationLifecycle(workspace.root, runtime=runtime), runtime


def append_sample(workspace, task_id, metadata=None):
    path = workspace.root / "saved.jsonl"
    record = json.loads(path.read_text().splitlines()[0])
    record.update(task_id=task_id, metadata=metadata or {})
    with path.open("a") as stream:
        stream.write(json.dumps(record) + "\n")


def test_live_activation_uses_one_population_and_lifetime_limit_across_reopen(
    setup_rule,
):
    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="live",
            max_evaluations=1,
            max_calls=0,
            request_id="activate",
        )
        assert (
            owner.step(activation_id=activation["id"], request_id="empty")["state"]
            == "idle"
        )
        append_sample(workspace, "late")
        append_sample(workspace, "recursive", {"research_kind": "assistant"})
        preview = workspace.preview_rule(rule_id="samples", version=1)
        assert preview["population"] == 2
        result = owner.step(activation_id=activation["id"], request_id="live")
        assert (
            result["evaluations"] == 1
            and workspace.scores()[0]["content"]["source"] == preview["sources"][1]
        )
        reopened, _runtime = lifecycle(workspace)
        try:
            assert (
                reopened.step(
                    activation_id=activation["id"], request_id="after-restart"
                )["state"]
                == "budget_exhausted"
            )
            assert len(workspace.scores()) == 1 and state["calls"] == []
        finally:
            _runtime.close()
    finally:
        runtime.close()


def test_activation_pause_stale_rule_retirement_and_replacement(setup_rule):
    workspace, definition, rule, state = setup_rule
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="backfill",
            max_evaluations=10,
            max_calls=0,
            request_id="activate",
        )
        identity = activation["id"]
        owner.change_state(activation_id=identity, state="paused", request_id="pause")
        assert (
            owner.step(activation_id=identity, request_id="paused")["state"] == "paused"
        )
        owner.change_state(activation_id=identity, state="active", request_id="resume")
        workspace.save_rule(
            rule_id="samples",
            expected_version=1,
            content={**rule, "enabled": False},
            request_id="disable",
        )
        result = owner.step(activation_id=identity, request_id="stale")
        assert result == owner.step(activation_id=identity, request_id="stale")
        assert result["reason"] == "rule_version_changed" and not workspace.scores()
        owner.change_state(activation_id=identity, state="retired", request_id="retire")
        with pytest.raises(ValueError, match="Retired"):
            owner.change_state(
                activation_id=identity, state="active", request_id="resurrect"
            )
        assert not state["calls"]
    finally:
        runtime.close()


def test_crash_after_evaluator_admission_restores_same_batch_without_duplicate_scores(
    setup_rule, monkeypatch
):
    workspace, definition, rule, _state = setup_rule
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="backfill",
            max_evaluations=10,
            max_calls=0,
            request_id="activate",
        )
        write = owner._write

        def crash(request, payload, action):
            if request == "crash":
                raise RuntimeError("constructed crash before activation receipt")
            return write(request, payload, action)

        monkeypatch.setattr(owner, "_write", crash)
        with pytest.raises(RuntimeError, match="constructed"):
            owner.step(activation_id=activation["id"], request_id="crash")
        assert len(workspace.scores()) == 1
        reopened, runtime2 = lifecycle(workspace)
        try:
            result = reopened.step(activation_id=activation["id"], request_id="recover")
            assert result["evaluations"] == 1 and len(workspace.scores()) == 1
            value = reopened.activation(activation_id=activation["id"])["content"]
            assert (
                value["admitted_evaluations"] == 1
                and value["pending"] is None
                and value["reserved_calls"] == 0
            )
        finally:
            runtime2.close()
    finally:
        runtime.close()


def test_model_activation_reserves_once_and_cancelled_prepared_scores_are_terminal(
    setup_rule,
):
    workspace, definition, rule, state = setup_rule
    definition.update(
        kind="llm", program="Judge nonempty", connection={"id": "local", "version": 1}
    )
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="backfill",
            max_evaluations=10,
            max_calls=1,
            limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 3},
            request_id="activate",
        )
        result = owner.step(activation_id=activation["id"], request_id="prepare")
        execution = result["execution"]
        assert execution["status"] == "prepared" and result["reserved_calls"] == 1
        runtime.cancel_execution(execution_id=execution["id"], request_id="cancel")
        owner.step(activation_id=activation["id"], request_id="reconcile-cancel")
        score = workspace.scores()[0]["content"]
        assert (
            score["state"] == "failed" and score["score"]["error"] == "not_dispatched"
        )
        append_sample(workspace, "after-cancel")
        assert (
            owner.step(activation_id=activation["id"], request_id="no-refund")["state"]
            == "budget_exhausted"
        )
        assert not state["calls"]
    finally:
        runtime.close()


def test_catalog_budget_blocks_before_model_preparation_and_freezes_rates(setup_rule):
    from alphadiana.services.research.pricing import PriceWorkspace

    workspace, definition, rule, state = setup_rule
    definition.update(
        kind="llm", program="Judge nonempty", connection={"id": "local", "version": 1}
    )
    save_rule(workspace, definition, rule)
    prices = PriceWorkspace(workspace.root)
    content = {
        "name": "Declared fixture",
        "currency": "USD",
        "as_of": "2026-11-15",
        "source": "Local constructed rates",
        "models": [
            {
                "model": "fixture",
                "provider": "local",
                "usd_per_million": dict.fromkeys(
                    ("input", "output", "cache_read", "cache_write"), 1
                ),
            }
        ],
    }
    prices.save_catalog(
        catalog_id="local", expected_version=0, content=content, request_id="prices"
    )
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="backfill",
            max_evaluations=1,
            max_calls=1,
            limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 3},
            price_budget={
                "catalog_id": "local",
                "version": 1,
                "max_estimated_usd": "0.01",
            },
            request_id="activate",
        )
        assert (
            owner.step(activation_id=activation["id"], request_id="budget")["state"]
            == "budget_exhausted"
        )
        assert not workspace.scores() and not state["calls"]
        prices.save_catalog(
            catalog_id="local",
            expected_version=1,
            content={
                **content,
                "models": [
                    {
                        **content["models"][0],
                        "usd_per_million": dict.fromkeys(
                            ("input", "output", "cache_read", "cache_write"), 0
                        ),
                    }
                ],
            },
            request_id="free",
        )
        assert (
            owner.activation(activation_id=activation["id"])["content"]["price_budget"][
                "catalog"
            ]["version"]
            == 1
        )
        assert (
            owner.step(activation_id=activation["id"], request_id="no-moving-price")[
                "state"
            ]
            == "budget_exhausted"
        )
    finally:
        runtime.close()


def test_automatic_model_dispatch_uses_existing_runtime_and_stops_at_lifetime_budget(
    setup_rule,
):
    workspace, definition, rule, state = setup_rule
    definition.update(
        kind="llm", program="Judge nonempty", connection={"id": "local", "version": 1}
    )
    save_rule(workspace, definition, rule)
    state["reply"] = '{"state":"present","value":true}'
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="backfill",
            max_evaluations=2,
            max_calls=1,
            limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 3},
            dispatch=True,
            request_id="activate",
        )
        result = owner.step(activation_id=activation["id"], request_id="run")
        for _ in range(200):
            execution = runtime.get_execution(execution_id=result["execution"]["id"])
            if execution["status"] not in {"prepared", "queued", "running"}:
                break
            time.sleep(0.01)
        assert execution["status"] == "completed"
        assert workspace.scores()[0]["content"]["score"] == {
            "state": "present",
            "value": True,
        }
        append_sample(workspace, "next")
        owner.step(activation_id=activation["id"], request_id="no-more")
        assert len(state["calls"]) == 1
    finally:
        runtime.close()


def test_unusable_pending_cut_can_be_abandoned_without_refunding_budget(
    setup_rule, monkeypatch
):
    workspace, definition, rule, _ = setup_rule
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        activation = owner.activate(
            rule_id="samples",
            version=1,
            mode="backfill",
            max_evaluations=1,
            max_calls=0,
            request_id="activate",
        )
        monkeypatch.setattr(
            owner.evaluators,
            "run_rule",
            lambda **kwargs: (_ for _ in ()).throw(ValueError("source changed")),
        )
        with pytest.raises(ValueError, match="source changed"):
            owner.step(activation_id=activation["id"], request_id="prepare")
        with pytest.raises(ValueError, match="Pause"):
            owner.abandon_pending(activation_id=activation["id"], request_id="early")
        owner.change_state(
            activation_id=activation["id"], state="paused", request_id="pause"
        )
        saved = owner.abandon_pending(
            activation_id=activation["id"], request_id="abandon"
        )["content"]
        assert saved["pending"] is None and saved["admitted_evaluations"] == 1
        assert saved["admissions"][0]["state"] == "abandoned; reservation retained"
    finally:
        runtime.close()


def test_lifecycle_tick_rotates_more_than_ten_rules_across_reopen(
    setup_rule, monkeypatch
):
    workspace, definition, rule, _ = setup_rule
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        for i in range(12):
            workspace.save_rule(
                rule_id=f"rule-{i}",
                expected_version=0,
                content=rule,
                request_id=f"rule-{i}",
            )
            owner.activate(
                rule_id=f"rule-{i}",
                version=1,
                mode="backfill",
                max_evaluations=1,
                max_calls=0,
                request_id=f"activation-{i}",
            )
        seen = []
        monkeypatch.setattr(
            owner,
            "step",
            lambda **kwargs: (
                seen.append(kwargs["activation_id"]) or {"state": "fixture"}
            ),
        )
        assert owner.tick()["activations"] == 10
        reopened = type(owner)(workspace.root, runtime=runtime)
        monkeypatch.setattr(
            reopened,
            "step",
            lambda **kwargs: (
                seen.append(kwargs["activation_id"]) or {"state": "fixture"}
            ),
        )
        reopened.tick()
        assert len(set(seen)) == 12
    finally:
        runtime.close()


def test_retention_blocks_live_rules_and_rechecks_new_activation_at_commit(
    setup_rule, monkeypatch
):
    from alphadiana.results.review.evidence import ReviewConflict
    from alphadiana.services.research.governance import GovernanceWorkspace

    workspace, definition, rule, _ = setup_rule
    save_rule(workspace, definition, rule)
    owner, runtime = lifecycle(workspace)
    try:
        governance = GovernanceWorkspace(workspace.root)
        preview = governance.retention_preview(run_ids=["saved"])
        write = governance._write

        def activation_before_write(request, payload, action):
            owner.activate(
                rule_id="samples",
                version=1,
                mode="live",
                max_evaluations=10,
                max_calls=0,
                request_id="concurrent-activation",
            )
            return write(request, payload, action)

        monkeypatch.setattr(governance, "_write", activation_before_write)
        with pytest.raises(ReviewConflict, match="Evaluation dependencies"):
            governance.apply_retention(
                preview=preview, confirm=True, request_id="retention"
            )
        assert (workspace.root / "saved.jsonl").is_file()
        assert (
            governance.retention_preview(run_ids=["saved"])["blockers"][0]["kind"]
            == "evaluation_activation"
        )
    finally:
        runtime.close()


@pytest.mark.parametrize("operator", ["is_json", "json_pointer"])
def test_deep_json_input_retains_a_typed_evaluator_failure(setup_rule, operator):
    workspace, definition, rule, state = setup_rule
    definition["program"] = {
        "operator": operator,
        "argument": "" if operator == "json_pointer" else None,
    }
    save_rule(workspace, definition, rule)
    path = workspace.root / "saved.jsonl"
    record = json.loads(path.read_text())
    record["predicted"] = "[" * 20000 + "0" + "]" * 20000
    path.write_text(json.dumps(record) + "\n")
    original = path.read_bytes()
    result = workspace.run_rule(rule_id="samples", version=1, request_id="deep-json")
    score = result["evaluations"][0]["content"]
    assert score["state"] == "failed"
    assert score["score"] == {"state": "error", "error": "RecursionError"}
    assert score["request_digest"] and score["source"]["sha256"]
    assert path.read_bytes() == original and not state["calls"]


def test_deep_provider_json_preserves_known_usage_and_typed_failure(setup_rule):
    from alphadiana.services.research.evaluators import complete_evaluation

    workspace, definition, rule, state = setup_rule
    definition.update(
        kind="llm", program="Judge nonempty", connection={"id": "local", "version": 1}
    )
    save_rule(workspace, definition, rule)
    prepared = workspace.run_rule(
        rule_id="samples",
        version=1,
        limits={"max_calls": 1, "max_output_tokens": 128, "deadline_seconds": 3},
        request_id="prepare",
    )
    result = {
        "content": "[" * 20000 + "0" + "]" * 20000,
        "usage": {"input_tokens": 3, "output_tokens": 2},
    }
    variant = prepared["execution"]["variants"][0]
    value = complete_evaluation(workspace, result, variant)
    assert value["score"] == {"state": "error", "error": "RecursionError"}
    score = workspace.scores()[0]["content"]
    assert score["state"] == "failed" and score["usage"] == result["usage"]
    assert not state["calls"]
