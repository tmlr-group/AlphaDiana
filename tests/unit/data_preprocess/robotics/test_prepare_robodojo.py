"""Constructed panel fixtures verify budgets; they do not certify Isaac Sim."""

from types import SimpleNamespace

import pytest

from alphadiana.data_preprocess import OutputFormat, read_prepared
from alphadiana.data_preprocess.robotics import prepare_robodojo
from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    PROTOCOL,
    TASK_HORIZONS,
    validate_robodojo_task,
)
from alphadiana.data_preprocess.robotics.protocols.robodojo_panel import case_specs


@pytest.fixture
def native(tmp_path, monkeypatch):
    cases = list(case_specs(0))
    source = tmp_path / "native"
    tasks = source / "task/RoboDojo/tasks"
    tasks.mkdir(parents=True)
    for case in cases:
        (tasks / f"{case['runtime_task']}.py").write_text(
            "class Task:\n    def reset(self):\n"
            f"        self.step_lim = {TASK_HORIZONS[case['task']]}\n"
        )
    panel = dict(panel_id=PROTOCOL, panel_sha256="a" * 64, cases=cases)
    monkeypatch.setattr(prepare_robodojo, "native_panel", lambda **kw: panel)
    return source


def build(native, root, **options):
    prepare_robodojo.prepare(
        native_checkout=native,
        output_root=root,
        output_format=OutputFormat.JSONL,
        **options,
    )
    return read_prepared("robodojo_panel60", "v1", root, split="test")


def task_for(row):
    payload = row.env_payload
    return SimpleNamespace(
        benchmark=payload["benchmark"],
        environment_version=payload["environment_version"],
        backend_metadata=payload,
    )


def test_explicit_extension_has_distinct_identity_and_preserves_native_panel(
    native, tmp_path
):
    baseline = build(native, tmp_path / "base")
    extended = build(native, tmp_path / "extended", extra_episode_steps=1000)
    assert len(baseline) == len(extended) == 60
    for old, new in zip(baseline, extended):
        assert old.task_uid != new.task_uid
        assert "extra_episode_steps" not in old.env_payload
        assert new.env_payload["extra_episode_steps"] == 1000
        assert (
            new.env_payload["max_episode_steps"]
            == old.env_payload["max_episode_steps"] + 1000
        )
        assert new.env_payload["case"] == old.env_payload["case"]
        assert new.env_payload["panel_sha256"] == old.env_payload["panel_sha256"]
        validate_robodojo_task(task_for(new))
    horizons = {
        row.env_payload["task_name"]: row.env_payload["max_episode_steps"]
        for row in extended
    }
    assert {
        name: horizons[name]
        for name in (
            "fold_clothes",
            "put_bottles_into_dustbin",
            "build_tower",
            "classify_objects",
        )
    } == {
        "fold_clothes": 1500,
        "put_bottles_into_dustbin": 1700,
        "build_tower": 2050,
        "classify_objects": 2100,
    }


@pytest.mark.parametrize("extra", [-1, True, 1.5, "1000"])
def test_invalid_extension_fails_before_panel_or_build(tmp_path, monkeypatch, extra):
    def forbidden(**kwargs):
        raise AssertionError("invalid input reached native panel preparation")

    monkeypatch.setattr(prepare_robodojo, "native_panel", forbidden)
    with pytest.raises(ValueError, match="extra_episode_steps"):
        build(tmp_path / "native", tmp_path / "data", extra_episode_steps=extra)
    assert not (tmp_path / "data").exists()


def test_declared_extension_cannot_hide_arbitrary_native_horizon(native, tmp_path):
    row = build(native, tmp_path / "data")[0]
    task = task_for(row)
    task.backend_metadata = {**task.backend_metadata, "extra_episode_steps": 1000}
    with pytest.raises(ValueError, match="horizon"):
        validate_robodojo_task(task)


def test_zero_extension_preserves_default_identity_and_payload(native, tmp_path):
    baseline = build(native, tmp_path / "base")
    explicit = build(native, tmp_path / "zero", extra_episode_steps=0)
    assert [(r.task_uid, r.env_payload) for r in baseline] == [
        (r.task_uid, r.env_payload) for r in explicit
    ]
