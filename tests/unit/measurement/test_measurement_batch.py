"""Calibration dispatch keeps gold out and never counts invalid as scored zero."""

import json
from dataclasses import replace

import pytest

from alphadiana.measurement.batch import run_calibration
from alphadiana.measurement.calibration import (
    CalibrationManifest,
    CalibrationSample,
    request_digest,
)
from alphadiana.measurement.contracts import (
    JudgeIdentity,
    JudgmentRequest,
    JudgmentResult,
)


def selection():
    request = JudgmentRequest("b" * 40, "one", 0, "Compute 2 + 2", "exactMatch", "4")
    sample = CalibrationSample(
        request.sample_id, request.item_id, request_digest(request), True, "normalized_exact"
    )
    return CalibrationManifest("b" * 40, (sample,), ()), (request,)


def identity(request, arm):
    return JudgeIdentity(
        "fixture",
        "high",
        "c" * 64,
        "0.85.1",
        "d" * 64,
        request.dataset_revision,
        request.item_id,
        request.solver_record_digest,
        arm=arm,
    )


def judge(arm, captured, *, invalid=False, wrong_id=False, drift=False):
    def measure(request, execution_id, output):
        captured.append(request.to_dict())
        selected_identity = identity(request, arm)
        if drift and len(captured) > 1:
            selected_identity = replace(selected_identity, instructions_digest="e" * 64)
        execution_id = "wrong" if wrong_id else execution_id
        if invalid:
            return JudgmentResult.invalid(
                sample_id=request.sample_id,
                identity=selected_identity,
                reason="timeout",
                execution_id=execution_id,
            )
        return JudgmentResult(
            request.sample_id,
            True,
            "correct",
            "Verified",
            ("calculation",),
            selected_identity,
            execution_id=execution_id,
        )

    return measure


def test_both_arms_repeats_and_invalid_denominator(tmp_path):
    manifest, requests = selection()
    calls = []
    output = tmp_path / "run"
    summary = run_calibration(
        manifest,
        requests,
        {"pi": judge("pi", calls), "direct": judge("direct", calls, invalid=True)},
        output=output,
    )
    assert len(calls) == 6
    assert all("ground_truth_correct" not in json.dumps(request) for request in calls)
    assert manifest.calibration[0].ground_truth_correct is True
    assert summary["arms"]["pi"]["accuracy"] == 1
    assert summary["arms"]["direct"]["accuracy"] is None
    assert summary["arms"]["direct"]["conservative_accuracy"] == 0
    assert summary["arms"]["direct"]["invalid_rate"] == 1
    rows = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    assert len({row["result"]["execution_id"] for row in rows}) == 6
    assert all(row["result"]["verdict"] is None for row in rows if row["arm"] == "direct")
    assert json.loads((output / "run.json").read_text())["status"] == "complete"
    with pytest.raises(FileExistsError):
        run_calibration(
            manifest,
            requests,
            {"pi": judge("pi", calls), "direct": judge("direct", calls)},
            output=output,
        )
    assert len(calls) == 6


@pytest.mark.parametrize(
    "options,error", [({"wrong_id": True}, "dispatched"), ({"drift": True}, "identity changed")]
)
def test_wrong_dispatch_or_changing_judge_stops_and_preserves_failure(tmp_path, options, error):
    manifest, requests = selection()
    calls = []
    output = tmp_path / "run"
    with pytest.raises(ValueError, match=error):
        run_calibration(
            manifest,
            requests,
            {"pi": judge("pi", calls, **options), "direct": judge("direct", calls)},
            output=output,
        )
    assert json.loads((output / "run.json").read_text())["status"] == "failed"
    assert not (output / "summary.json").exists()


def test_bad_selection_never_calls_model_or_creates_output(tmp_path):
    manifest, requests = selection()
    calls = []
    with pytest.raises(ValueError, match="complete"):
        run_calibration(
            manifest,
            (),
            {"pi": judge("pi", calls), "direct": judge("direct", calls)},
            output=tmp_path / "run",
        )
    assert calls == []
    assert not (tmp_path / "run").exists()
