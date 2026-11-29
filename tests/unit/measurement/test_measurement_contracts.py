"""Reference-free judgment request/result and projection boundaries."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from alphadiana.measurement.contracts import (
    JudgeIdentity,
    JudgmentRequest,
    JudgmentResult,
    MeasurementUsage,
    ProtectedFieldError,
    RequestValidationError,
    invalid_judgment,
    parse_judgment_output,
    project_solver_record,
)


def request(**overrides: object) -> JudgmentRequest:
    fields: dict[str, object] = {
        "dataset_revision": "dataset-2026-09-15",
        "task_id": "item-1",
        "sample_index": 0,
        "problem": "Compute 2 + 2.",
        "answer_type": "exactMatch",
        "solver_final_answer": "4",
        "solver_trajectory": (
            {"type": "message", "role": "assistant", "content": "I calculate 4."},
        ),
    }
    fields.update(overrides)
    return JudgmentRequest(**fields)


def identity(req: JudgmentRequest, **overrides: object) -> JudgeIdentity:
    fields: dict[str, object] = {
        "model": "gpt-5.6",
        "reasoning": {"effort": "xhigh"},
        "instructions_digest": "a" * 64,
        "pi_version": "pi-0.1.0",
        "image_digest": "sha256:" + "b" * 64,
        "dataset_revision": req.dataset_revision,
        "item_id": req.item_id,
        "solver_record_digest": req.solver_record_digest,
    }
    fields.update(overrides)
    return JudgeIdentity(**fields)


def test_request_is_immutable_and_round_trips_without_private_fields():
    req = request()
    encoded = req.to_dict()
    assert JudgmentRequest.from_dict(encoded) == req
    assert req.solver_record_digest == JudgmentRequest.from_dict(encoded).solver_record_digest
    assert "ground_truth" not in req.to_json()
    with pytest.raises(FrozenInstanceError):
        req.problem = "changed"  # type: ignore[misc]
    with pytest.raises(TypeError):
        req.solver_trajectory[0]["content"] = "changed"  # type: ignore[index]


def test_request_rejects_unknown_and_protected_nested_fields():
    payload = request().to_dict()
    with pytest.raises(RequestValidationError, match="undeclared"):
        JudgmentRequest.from_dict({**payload, "scorer_metadata": {"private": "x"}})

    trajectory = list(payload["solver_trajectory"])
    trajectory[0] = {**trajectory[0], "unexpected": "x"}
    with pytest.raises(RequestValidationError, match="solver_trajectory"):
        JudgmentRequest.from_dict({**payload, "solver_trajectory": trajectory})

    trajectory[0] = {
        "type": "message",
        "role": "assistant",
        "content": "I saw it",
        "tool_calls": [{"id": "c1", "tool": "python", "input": {"ground_truth": "x"}}],
    }
    with pytest.raises(ProtectedFieldError, match="ground_truth"):
        JudgmentRequest.from_dict({**payload, "solver_trajectory": trajectory})


def test_raw_projection_drops_actual_private_fields_and_unknown_columns():
    req = project_solver_record(
        {
            "task_id": "item-1",
            "sample_index": 0,
            "problem": "Compute 2 + 2.",
            "predicted": "4",
            "answer_type": "exactMatch",
            "dataset_revision": "dataset-2026-09-15",
            "attachments": {"prompt.txt": "a" * 64},
            "trajectory": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": "The answer is 4.",
                    "private_provider_column": "PRIVATE_SENTINEL",
                },
                {
                    "type": "tool_use",
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "tool": "python",
                            "input": {"expression": "2+2", "reference_answer": "PRIVATE_GOLD"},
                        }
                    ],
                },
            ],
            "ground_truth": "PRIVATE_GOLD",
            "score": 1.0,
            "scorer_rationale": "PRIVATE_RATIONALE",
            "metadata": {"scorer_credentials": "PRIVATE_CREDENTIAL"},
            "private_provider_column": "PRIVATE_SENTINEL",
            "trajectory_ref": "private://evaluator/normalized_trace.json",
        }
    )
    encoded = req.to_json()
    assert "PRIVATE_GOLD" not in encoded
    assert "PRIVATE_RATIONALE" not in encoded
    assert "PRIVATE_CREDENTIAL" not in encoded
    assert "PRIVATE_SENTINEL" not in encoded
    assert req.attachment_refs == ("prompt.txt#sha256:" + "a" * 64,)
    assert req.solver_trajectory_ref is None

    safe = project_solver_record(
        {
            **{
                "task_id": "item-1",
                "sample_index": 0,
                "problem": "Compute 2 + 2.",
                "predicted": "4",
                "answer_type": "exactMatch",
                "dataset_revision": "dataset-2026-09-15",
                "trajectory": [],
            },
            "trajectory_ref": "private://evaluator/normalized_trace.json",
        },
        solver_trajectory_ref="solver://sha256/" + "c" * 64,
    )
    assert safe.solver_trajectory_ref == "solver://sha256/" + "c" * 64

    with pytest.raises(ValueError, match="content-addressed"):
        project_solver_record(
            {
                "task_id": "item-1",
                "sample_index": 0,
                "problem": "Compute 2 + 2.",
                "predicted": "4",
                "answer_type": "exactMatch",
                "dataset_revision": "dataset-2026-09-15",
                "trajectory": [],
            },
            solver_trajectory_ref="private://evaluator/normalized_trace.json",
        )


@pytest.mark.parametrize(
    "trajectory",
    [
        None,
        "not a trajectory",
        1,
        [None],
        [{"type": "tool_use", "role": "assistant", "tool_calls": "not a list"}],
        [
            {
                "type": "tool_use",
                "role": "assistant",
                "tool_calls": ["not a mapping"],
            }
        ],
    ],
)
def test_raw_projection_rejects_malformed_trajectory_shapes(trajectory: object):
    with pytest.raises((TypeError, RequestValidationError)):
        project_solver_record(
            {
                "task_id": "item-1",
                "sample_index": 0,
                "problem": "Compute 2 + 2.",
                "predicted": "4",
                "answer_type": "exactMatch",
                "dataset_revision": "dataset-2026-09-15",
                "trajectory": trajectory,
            }
        )


def test_empty_solver_answer_is_explicitly_supported_for_no_answer_labels():
    req = request(solver_final_answer="")
    assert req.final_answer == ""


def test_raw_projection_can_read_task_metadata_without_publishing_it():
    req = project_solver_record(
        {
            "task_id": "item-2",
            "sample_index": 1,
            "problem": "Choose A.",
            "predicted": "A",
            "task_metadata": {
                "answer_type": "multipleChoice",
                "revision": "dataset-2026-09-15",
                "reference_answer": "PRIVATE_GOLD",
            },
            "attachments": {"input.txt": b"fixture"},
        }
    )
    assert req.answer_type == "multipleChoice"
    assert req.attachment_refs[0].startswith("input.txt#sha256:")
    assert "PRIVATE_GOLD" not in req.to_json()


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("not JSON", "parse_failure"),
        (None, "parse_failure"),
        (
            '{"verdict":"correct","verdict":"incorrect","rationale":"?","evidence":[]}',
            "protocol_violation",
        ),
        ('{"verdict":"cannot determine","rationale":"?","evidence":[]}', "cannot_determine"),
        ('{"verdict":"maybe","rationale":"?","evidence":[]}', "protocol_violation"),
        ('{"verdict":[],"rationale":"?","evidence":[]}', "protocol_violation"),
        ('{"verdict":{},"rationale":"?","evidence":[]}', "protocol_violation"),
        ('{"verdict":"correct","rationale":"?","evidence":[],"score":1}', "protocol_violation"),
    ],
)
def test_judge_output_failures_are_invalid_and_never_incorrect(raw: str, reason: str):
    req = request()
    result = parse_judgment_output(raw, sample_id=req.sample_id, identity=identity(req))
    assert not result.valid
    assert result.verdict is None
    assert result.invalid_reason == reason


@pytest.mark.parametrize("reason", ["timeout", "provider_error", "pi_runtime_error"])
def test_runtime_failures_are_invalid_with_preserved_reason(reason: str):
    req = request()
    result = invalid_judgment(
        reason,
        sample_id=req.sample_id,
        identity=identity(req),
        error="private provider detail is retained in the private result only",
        usage=MeasurementUsage(model_calls=1),
    )
    assert result.valid is False
    assert result.verdict is None
    assert result.invalid_reason == reason
    assert result.usage.model_calls == 1


def test_result_constructor_and_wire_cannot_smuggle_private_text_as_error_classification():
    req = request()
    with pytest.raises(ValueError, match="known invalid_reason"):
        JudgmentResult.invalid(
            sample_id=req.sample_id,
            identity=identity(req),
            reason="PRIVATE_INSTRUCTION_SENTINEL",
        )
    result = invalid_judgment("timeout", sample_id=req.sample_id, identity=identity(req))
    payload = {**result.to_dict(), "invalid_reason": "PRIVATE_INSTRUCTION_SENTINEL"}
    with pytest.raises(ValueError, match="known invalid_reason"):
        JudgmentResult.from_dict(payload)


def test_valid_binary_result_carries_identity_usage_and_trace_reference():
    req = request()
    result = parse_judgment_output(
        '{"verdict":"incorrect","rationale":"The final value is wrong.","evidence":["step-2"]}',
        sample_id=req.sample_id,
        identity=identity(req, arm="direct"),
        usage=MeasurementUsage(prompt_tokens=10, completion_tokens=8, model_calls=1),
        execution_id="measurement-1",
        trace_ref="private://measurement-1/normalized_trace.json",
    )
    restored = type(result).from_dict(result.to_dict())
    assert restored == result
    assert restored.judge_identity.arm == "direct"
    assert restored.trace_ref.startswith("private://")
