"""Contracts for independent, public Math benchmark records."""

from __future__ import annotations

import json
from copy import copy, deepcopy
from dataclasses import FrozenInstanceError, asdict, replace
from types import SimpleNamespace

import pytest

from alphadiana.data_preprocess.math.task import MathTask, bind_math_task, metadata_record


def test_task_owns_an_immutable_snapshot_of_nested_metadata() -> None:
    source = {"assets": [{"path": "diagram.png", "dimensions": [320, 240]}]}
    task = MathTask(input_id="task-1", problem="Find x.\n", metadata=source)
    source["assets"][0]["path"] = "changed.png"
    source["assets"][0]["dimensions"].append(3)

    assert task.problem == "Find x.\n"
    assert task.metadata["assets"][0]["path"] == "diagram.png"
    assert task.metadata["assets"][0]["dimensions"] == (320, 240)
    with pytest.raises(FrozenInstanceError):
        task.problem = "Changed"
    with pytest.raises(TypeError):
        task.metadata["assets"] = ()
    with pytest.raises(TypeError):
        task.metadata["assets"][0]["path"] = "changed.png"
    with pytest.raises(TypeError):
        task.metadata["assets"][0]["dimensions"][0] = 640
    with pytest.raises(TypeError):
        task.metadata.update({"extra": True})
    with pytest.raises(TypeError):
        task.metadata["assets"][0].pop("path")


def test_metadata_record_preserves_json_shape_without_mutating_task() -> None:
    source = {
        "assets": [{"path": "diagram.png", "dimensions": [320, 240]}],
        "provenance": {"verified": True, "revision": None, "score": 2.5},
    }
    task = MathTask(input_id="task-1", problem="Find x.", metadata=source)

    record = metadata_record(task.metadata)

    assert json.loads(json.dumps(record, allow_nan=False)) == source
    record["assets"][0]["dimensions"].append(3)
    record["provenance"]["verified"] = False
    assert metadata_record(task.metadata) == source
    assert metadata_record(task.metadata) is not record


def test_task_metadata_supports_json_and_standard_copy_operations() -> None:
    source = {"assets": [{"path": "diagram.png", "dimensions": [320, 240]}]}
    task = MathTask(input_id="task-1", problem="Find x.", metadata=source)

    assert json.loads(json.dumps(task.metadata, allow_nan=False)) == source
    for copied_task in (copy(task), deepcopy(task)):
        assert copied_task == task
        assert json.loads(json.dumps(copied_task.metadata, allow_nan=False)) == source
        with pytest.raises(TypeError):
            copied_task.metadata["assets"][0]["path"] = "changed.png"
    assert json.loads(json.dumps(asdict(task), allow_nan=False)) == {
        "input_id": "task-1",
        "problem": "Find x.",
        "metadata": source,
    }


def test_task_replace_preserves_validation_and_metadata_isolation() -> None:
    task = MathTask(
        input_id="task-1",
        problem="Find x.",
        metadata={"provenance": {"revision": "abc"}},
    )

    renamed = replace(task, input_id="task-2")
    changed_metadata = {"provenance": {"revision": "def"}}
    revised = replace(task, metadata=changed_metadata)
    changed_metadata["provenance"]["revision"] = "changed"

    assert renamed.input_id == "task-2"
    assert renamed.metadata == task.metadata
    assert revised.metadata["provenance"]["revision"] == "def"
    assert task.metadata["provenance"]["revision"] == "abc"
    with pytest.raises(TypeError):
        renamed.metadata["provenance"]["revision"] = "changed"
    with pytest.raises(ValueError, match="input_id must be a non-empty string"):
        replace(task, input_id="")


@pytest.mark.parametrize(
    ("metadata", "message"),
    [
        ({1: "value"}, "keys must be strings"),
        ({"nested": [{1: "value"}]}, "metadata.nested\\[0\\] keys must be strings"),
        ({"value": float("nan")}, "must not contain NaN or infinity"),
        ({"value": float("inf")}, "must not contain NaN or infinity"),
        ({"value": b"bytes"}, "only JSON-compatible values"),
        ({"value": {1, 2}}, "only JSON-compatible values"),
        ({"value": object()}, "only JSON-compatible values"),
    ],
)
def test_task_rejects_metadata_that_cannot_round_trip_as_json(
    metadata: object, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MathTask(input_id="task-1", problem="Find x.", metadata=metadata)


@pytest.mark.parametrize(
    ("fields", "error", "message"),
    [
        ({"input_id": ""}, ValueError, "input_id must be a non-empty string"),
        ({"input_id": 1}, ValueError, "input_id must be a non-empty string"),
        ({"problem": " "}, ValueError, "problem must be a non-empty string"),
        ({"problem": None}, ValueError, "problem must be a non-empty string"),
        ({"metadata": []}, TypeError, "metadata must be a mapping"),
    ],
)
def test_task_validates_identity_and_metadata(
    fields: dict[str, object], error: type[Exception], message: str
) -> None:
    arguments = {"input_id": "task-1", "problem": "Find x.", **fields}
    with pytest.raises(error, match=message):
        MathTask(**arguments)


def test_binding_validates_and_snapshots_task_shaped_inputs() -> None:
    source = SimpleNamespace(
        input_id="task-1",
        problem="Find x.",
        metadata={"provenance": {"revision": "abc"}},
    )

    task = bind_math_task(source)
    source.metadata["provenance"]["revision"] = "changed"

    assert task.metadata["provenance"]["revision"] == "abc"
    assert bind_math_task(task) is task
    source.metadata = {"invalid": object()}
    with pytest.raises(ValueError, match="only JSON-compatible values"):
        bind_math_task(source)
    with pytest.raises(TypeError, match="task must provide input_id, problem, and metadata"):
        bind_math_task(object())
