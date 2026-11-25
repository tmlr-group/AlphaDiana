"""Run a frozen calibration selection through both measurement arms.

Only public requests cross the callback boundary. The protected manifest stays
in this evaluator-owned orchestrator. A new output directory records one run;
rerunning does not replace earlier stochastic measurements.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

from .calibration import CalibrationManifest
from .contracts import JudgmentRequest, JudgmentResult

Measure = Callable[[JudgmentRequest, str, Path], JudgmentResult]


def run_calibration(
    manifest: CalibrationManifest,
    requests: tuple[JudgmentRequest, ...],
    judges: Mapping[str, Measure],
    *,
    output: Path,
    repeats: int = 3,
) -> dict:
    """Measure each sample three times per arm, retaining invalid verdicts.

    Callbacks accept ``(public_request, execution_id, private_output_dir)``.
    Each callback closes over a frozen Pi or direct judge configuration; it
    must classify execution failures as invalid ``JudgmentResult`` records.
    Exceptions outside that protocol stop the run and leave its completed
    records available for diagnosis. There is deliberately no implicit retry
    or resume of a partially executed remote-model run.
    """
    requests = tuple(requests)
    judges = dict(judges)
    manifest.validate_requests(requests)
    if set(judges) != {"pi", "direct"} or not all(callable(judge) for judge in judges.values()):
        raise ValueError("calibration requires both pi and direct judge callbacks")
    if type(repeats) is not int or repeats < 1:
        raise ValueError("repeats must be a positive integer")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    state = {
        "schema_version": "alphahebe.measurement-batch.v1",
        "manifest_digest": manifest.digest,
        "dataset_revision": manifest.dataset_revision,
        "sample_ids": [request.sample_id for request in requests],
        "arms": ["pi", "direct"],
        "repeats": repeats,
        "status": "running",
    }
    _write(output / "run.json", state)
    results: list[dict] = []
    identities: dict[str, dict] = {}
    try:
        with (output / "results.jsonl").open("x") as stream:
            for arm in ("pi", "direct"):
                for repeat in range(repeats):
                    for request in requests:
                        execution_id = uuid.uuid4().hex
                        result = judges[arm](request, execution_id, output / execution_id)
                        if (
                            not isinstance(result, JudgmentResult)
                            or result.sample_id != request.sample_id
                            or result.execution_id != execution_id
                            or result.judge_identity.arm != arm
                            or result.judge_identity.dataset_revision != request.dataset_revision
                            or result.judge_identity.item_id != request.item_id
                            or result.judge_identity.solver_record_digest
                            != request.solver_record_digest
                        ):
                            raise ValueError("judge result does not bind the dispatched request")
                        identity = result.judge_identity.to_dict()
                        for field in ("dataset_revision", "item_id", "solver_record_digest"):
                            identity.pop(field)
                        if arm in identities and identities[arm] != identity:
                            raise ValueError("judge identity changed within the frozen batch")
                        identities[arm] = identity
                        row = {"arm": arm, "repeat": repeat, "result": result.to_dict()}
                        stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
                        stream.flush()
                        results.append(row)
    except BaseException as exc:
        state["status"] = (
            "interrupted" if isinstance(exc, (KeyboardInterrupt, SystemExit)) else "failed"
        )
        state["error_type"] = type(exc).__name__
        _write(output / "run.json", state)
        raise
    summary = summarize_calibration(manifest, results)
    _write(output / "summary.json", summary)
    state["status"] = "complete"
    _write(output / "run.json", state)
    return summary


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n")
    path.chmod(0o600)


def summarize_calibration(manifest: CalibrationManifest, records: list[dict]) -> dict:
    """A's small live-run summary; B owns the full stratified evaluation report."""
    labels = {sample.sample_id: sample.ground_truth_correct for sample in manifest.calibration}
    summary = {"manifest_digest": manifest.digest, "arms": {}}
    for arm in ("pi", "direct"):
        selected = [record["result"] for record in records if record["arm"] == arm]
        valid = [result for result in selected if result["valid"]]
        agrees = sum(
            (result["verdict"] == "correct") == labels[result["sample_id"]] for result in valid
        )
        false_accepts = sum(
            result["verdict"] == "correct" and not labels[result["sample_id"]] for result in valid
        )
        summary["arms"][arm] = {
            "measurements": len(selected),
            "valid": len(valid),
            "invalid": len(selected) - len(valid),
            "accuracy": agrees / len(valid) if valid else None,
            "invalid_rate": (len(selected) - len(valid)) / len(selected) if selected else None,
            "conservative_accuracy": agrees / len(selected) if selected else None,
            "false_accepts": false_accepts,
        }
    return summary
