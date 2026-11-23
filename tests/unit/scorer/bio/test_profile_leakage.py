"""Leakage, call-budget, and test-once enforcement tests for profile evaluation."""

from __future__ import annotations

import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from alphadiana.scorer.bio import (
    EvaluationBudgetExhausted,
    EvaluationSandboxError,
    FinalProfileEvaluationBundle,
    ProfileSubmission,
    TestAlreadyConsumed,
    TestOnceLedger,
    ValidationBudget,
    compute_gene_axis_digest,
    evaluate_profile_validation,
    run_profile_aggregate,
)
from alphadiana.scorer.bio.profile_entrypoint import evaluate_profile_request, main

GENES = ("G0", "G1", "G2", "G3", "G4")
GENE_DIGEST = compute_gene_axis_digest(GENES)
PERTS = ("P1", "P2", "P3")


def _bundle() -> dict[str, object]:
    return {
        "schema_version": 1,
        "unit_id": "norman_k562-seed42",
        "grading_config_digest": f"sha256:{'a' * 64}",
        "gene_axis_digest": GENE_DIGEST,
        "n_genes": 5,
        "top_k_de": 3,
        "de_exclude_dropouts": False,
        "des_status": "deferred",
        "perturbation_ids": list(PERTS),
        "ctrl_mean": [10.0, 20.0, 30.0, 40.0, 50.0],
        "train_mean": [10.5, 20.5, 29.5, 40.5, 50.0],
        "true_profiles": {
            "P1": [13.0, 20.0, 27.0, 41.0, 50.0],
            "P2": [9.0, 24.0, 30.0, 38.0, 51.0],
            "P3": [10.0, 18.0, 34.0, 40.0, 47.0],
        },
        "de_indices": {
            "P1": [0, 2, 3],
            "P2": [1, 3, 0],
            "P3": [2, 4, 1],
        },
    }


def _submission() -> ProfileSubmission:
    return ProfileSubmission.validate(
        {
            "P1": [12.5, 20.1, 27.5, 40.8, 50.0],
            "P2": [9.2, 23.5, 30.1, 38.5, 50.8],
            "P3": [10.1, 18.4, 33.5, 40.1, 47.4],
        },
        PERTS,
        gene_axis_digest=GENE_DIGEST,
        expected_gene_axis_digest=GENE_DIGEST,
        expected_n_genes=5,
    )


class InProcessProfileRunner:
    def __init__(self, *, fail: bool = False, leak_per_pert: bool = False) -> None:
        self.calls: list[dict[str, object]] = []
        self.fail = fail
        self.leak_per_pert = leak_per_pert

    def __call__(self, request: dict[str, object]) -> dict[str, object]:
        self.calls.append(request)
        if self.fail:
            raise RuntimeError("SECRET_TRUE_PROFILE_PATH /private/labels")
        result = evaluate_profile_request(_bundle(), request)
        if self.leak_per_pert:
            result["per_perturbation"] = {"P1": {"mae": 0.1}}
        return result


def test_entrypoint_returns_strict_aggregates_and_baselines_only() -> None:
    sub = _submission()
    result = evaluate_profile_request(
        _bundle(),
        {"schema_version": 1, "submissions": {"candidate": sub.to_wire()}},
    )
    assert set(result) == {
        "schema_version",
        "aggregates",
        "baselines",
        "improvements_over_baselines",
    }
    serialized = json.dumps(result)
    for forbidden in ("P1", "P2", "P3", "true_profiles", "de_indices", "ctrl_mean"):
        assert forbidden not in serialized

    assert set(result["baselines"]) == {"cell_mean", "train_mean"}
    assert result["baselines"]["cell_mean"]["p_delta_top20"] == 0.0
    assert result["baselines"]["cell_mean"]["pds"] == pytest.approx(0.5)
    assert result["baselines"]["train_mean"]["pds"] == pytest.approx(0.5)
    assert result["improvements_over_baselines"]["candidate"]["cell_mean"]["p_delta_top20"] is None


def test_run_profile_aggregate_rejects_leaked_per_perturbation_fields() -> None:
    runner = InProcessProfileRunner(leak_per_pert=True)
    with pytest.raises(EvaluationSandboxError, match="unexpected schema"):
        run_profile_aggregate(runner, {"candidate": _submission()})


def test_entrypoint_main_redacts_all_failure_details(tmp_path: Path) -> None:
    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text("SECRET_GROUND_TRUTH_VECTOR", encoding="utf-8")
    stdout = io.StringIO()
    exit_code = main(
        bundle_path=bundle_path,
        stdin=io.StringIO(
            json.dumps({"schema_version": 1, "submissions": {"x": _submission().to_wire()}})
        ),
        stdout=stdout,
    )
    assert exit_code == 1
    assert stdout.getvalue() == ""


def test_validation_budget_enforces_max_calls_and_does_not_refund_failures() -> None:
    runner = InProcessProfileRunner()
    budget = ValidationBudget(2)
    res1 = evaluate_profile_validation(runner, budget, _submission())
    res2 = evaluate_profile_validation(runner, budget, _submission())
    assert res1.aggregates["validation"] == res2.aggregates["validation"]
    assert budget.remaining == 0

    with pytest.raises(EvaluationBudgetExhausted):
        evaluate_profile_validation(runner, budget, _submission())
    assert len(runner.calls) == 2

    # Failure consumes budget and redacts runner exception text.
    failing_runner = InProcessProfileRunner(fail=True)
    fail_budget = ValidationBudget(1)
    with pytest.raises(EvaluationSandboxError) as caught:
        evaluate_profile_validation(failing_runner, fail_budget, _submission())
    assert "SECRET_TRUE_PROFILE_PATH" not in str(caught.value)
    assert fail_budget.remaining == 0
    with pytest.raises(EvaluationBudgetExhausted):
        evaluate_profile_validation(failing_runner, fail_budget, _submission())


def test_final_evaluation_runs_once_only_with_test_once_ledger(tmp_path: Path) -> None:
    runner = InProcessProfileRunner()
    bundle = FinalProfileEvaluationBundle(
        runner=runner,
        ledger=TestOnceLedger(tmp_path),
        scope="profile-task+binding-v1",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )
    result = bundle.evaluate(initial=_submission(), final=_submission())
    assert len(runner.calls) == 1
    assert result.baselines["cell_mean"].p_delta_top20 == 0.0
    assert result.baselines["cell_mean"].pds == pytest.approx(0.5)

    with pytest.raises(TestAlreadyConsumed):
        bundle.evaluate(initial=_submission(), final=_submission())
    assert len(runner.calls) == 1


def test_final_evaluation_preflight_failure_does_not_consume_ledger(tmp_path: Path) -> None:
    bundle = FinalProfileEvaluationBundle(
        runner=InProcessProfileRunner(),
        ledger=TestOnceLedger(tmp_path),
        scope="preflight-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )
    with pytest.raises(ValueError, match="missing"):
        bundle.evaluate(initial=_submission(), final={"P1": [1.0, 2.0, 3.0, 4.0, 5.0]})
    assert not bundle.ledger.consumed("preflight-scope")


def test_final_evaluation_oversized_request_does_not_consume_ledger(tmp_path: Path) -> None:
    """Regression test for F7: local max_input_bytes rejection must not burn final test."""
    runner = InProcessProfileRunner()
    runner.max_input_bytes = 64  # type: ignore[attr-defined]
    ledger = TestOnceLedger(tmp_path)
    bundle = FinalProfileEvaluationBundle(
        runner=runner,
        ledger=ledger,
        scope="size-preflight-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )
    with pytest.raises(EvaluationSandboxError, match="size limit"):
        bundle.evaluate(initial=_submission(), final=_submission())
    assert len(runner.calls) == 0
    assert not ledger.consumed("size-preflight-scope")

    # Once size limit accommodates the batch, the unburned ledger permits the one-shot run.
    runner.max_input_bytes = 65536  # type: ignore[attr-defined]
    result = bundle.evaluate(initial=_submission(), final=_submission())
    assert len(runner.calls) == 1
    assert ledger.consumed("size-preflight-scope")
    assert result.baselines["cell_mean"].pds == pytest.approx(0.5)

    # Conversely, a runner failure AFTER preflight still consumes the ledger permanently.
    crash_runner = InProcessProfileRunner(fail=True)
    crash_bundle = FinalProfileEvaluationBundle(
        runner=crash_runner,
        ledger=ledger,
        scope="post-claim-crash-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )
    with pytest.raises(EvaluationSandboxError):
        crash_bundle.evaluate(initial=_submission(), final=_submission())
    assert ledger.consumed("post-claim-crash-scope")


def test_final_evaluation_ledger_is_atomic_under_concurrency(tmp_path: Path) -> None:
    ledger = TestOnceLedger(tmp_path)
    bundle = FinalProfileEvaluationBundle(
        runner=InProcessProfileRunner(),
        ledger=ledger,
        scope="concurrent-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )

    def attempt() -> str:
        try:
            bundle.evaluate(initial=_submission(), final=_submission())
            return "ran"
        except TestAlreadyConsumed:
            return "blocked"

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(10)))
    assert outcomes.count("ran") == 1
    assert outcomes.count("blocked") == 9


def test_final_evaluation_batch_limits_preflight_before_ledger_claim(
    tmp_path: Path, monkeypatch
) -> None:
    """Regression test for F13: excessive submission counts or decoded scalar totals
    must fail preflight before claiming the one-shot TestOnceLedger."""
    from alphadiana.scorer.bio import profile_bundle as profile_bundle_mod

    runner = InProcessProfileRunner()
    ledger = TestOnceLedger(tmp_path)
    bundle = FinalProfileEvaluationBundle(
        runner=runner,
        ledger=ledger,
        scope="batch-limit-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )

    with pytest.raises(ValueError, match="maximum batch size"):
        bundle.evaluate(
            initial=_submission(),
            final=_submission(),
            controls={"c1": _submission(), "c2": _submission(), "c3": _submission()},
        )
    assert len(runner.calls) == 0
    assert not ledger.consumed("batch-limit-scope")

    monkeypatch.setattr(profile_bundle_mod, "MAX_PROFILE_BATCH_VALUES", 20)
    with pytest.raises(EvaluationSandboxError, match="decoded batch value limit"):
        bundle.evaluate(initial=_submission(), final=_submission())
    assert len(runner.calls) == 0
    assert not ledger.consumed("batch-limit-scope")


def test_byte_transport_reuses_preflight_payload_without_reserializing(
    tmp_path: Path, monkeypatch
) -> None:
    """Regression test for F19: Podman-style run_bytes transports serialize once."""
    from alphadiana.scorer.bio import profile_bundle as profile_bundle_mod

    dumps_calls = 0
    real_dumps = json.dumps

    def counting_dumps(obj, *args, **kwargs):
        nonlocal dumps_calls
        if isinstance(obj, dict) and "submissions" in obj:
            dumps_calls += 1
        return real_dumps(obj, *args, **kwargs)

    class ByteRunner:
        max_input_bytes = 65536

        def __init__(self) -> None:
            self.payloads: list[bytes] = []

        def __call__(self, request: dict[str, object]) -> dict[str, object]:
            raise AssertionError("mapping __call__ should be bypassed when run_bytes exists")

        def run_bytes(self, payload: bytes) -> dict[str, object]:
            self.payloads.append(payload)
            return evaluate_profile_request(_bundle(), json.loads(payload.decode("utf-8")))

    monkeypatch.setattr(profile_bundle_mod.json, "dumps", counting_dumps)
    runner = ByteRunner()
    bundle = FinalProfileEvaluationBundle(
        runner=runner,
        ledger=TestOnceLedger(tmp_path),
        scope="byte-reuse-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )
    res = bundle.evaluate(initial=_submission(), final=_submission())
    assert dumps_calls == 1
    assert len(runner.payloads) == 1
    assert res.baselines["cell_mean"].pds == pytest.approx(0.5)


def test_constant_predicted_rows_succeed_under_validation_and_final_ledger(
    tmp_path: Path,
) -> None:
    """Regression test: all-zero or constant predicted rows must evaluate cleanly
    rather than crashing after claiming ValidationBudget or TestOnceLedger."""
    zero_sub = ProfileSubmission.validate(
        {
            "P1": [0.0, 0.0, 0.0, 0.0, 0.0],
            "P2": [9.2, 23.5, 30.1, 38.5, 50.8],
            "P3": [0.0, 0.0, 0.0, 0.0, 0.0],
        },
        PERTS,
        gene_axis_digest=GENE_DIGEST,
        expected_gene_axis_digest=GENE_DIGEST,
        expected_n_genes=5,
    )
    runner = InProcessProfileRunner()
    budget = ValidationBudget(2)
    val_res = evaluate_profile_validation(runner, budget, zero_sub)
    assert budget.remaining == 1
    assert 0.0 <= val_res.aggregates["validation"].all_gene_pearson <= 1.0

    final_bundle = FinalProfileEvaluationBundle(
        runner=runner,
        ledger=TestOnceLedger(tmp_path),
        scope="constant-row-scope",
        evaluation_index=PERTS,
        gene_axis_digest=GENE_DIGEST,
        n_genes=5,
    )
    final_res = final_bundle.evaluate(initial=zero_sub, final=_submission())
    assert final_res.initial.all_gene_pearson < final_res.final.all_gene_pearson


def test_entrypoint_rejects_missing_or_invalid_de_exclude_dropouts_and_extra_keys() -> None:
    req = {"schema_version": 1, "submissions": {"candidate": _submission().to_wire()}}

    missing_flag = _bundle()
    del missing_flag["de_exclude_dropouts"]
    with pytest.raises(ValueError, match="unexpected schema"):
        evaluate_profile_request(missing_flag, req)

    extra_key = _bundle()
    extra_key["unexpected_field"] = 123
    with pytest.raises(ValueError, match="unexpected schema"):
        evaluate_profile_request(extra_key, req)

    non_bool_flag = _bundle()
    non_bool_flag["de_exclude_dropouts"] = 0
    with pytest.raises(TypeError, match="de_exclude_dropouts must be a bool"):
        evaluate_profile_request(non_bool_flag, req)
