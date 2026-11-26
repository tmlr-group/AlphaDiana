"""Official task coverage and variant boundaries, without a simulator."""

import copy
from collections import Counter
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.robotics.robodojo import RoboDojoBenchmark
from alphadiana.data_preprocess.robotics.protocols import robodojo_official as official
from alphadiana.data_preprocess.robotics.protocols import robodojo_panel as panels
from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    ROBODOJO_REVISION,
    validate_robodojo_task,
)


def task_for(case):
    return SimpleNamespace(
        benchmark="robodojo",
        environment_version=ROBODOJO_REVISION,
        backend_metadata=dict(
            protocol=official.PROTOCOL,
            source_revision=ROBODOJO_REVISION,
            suite="robodojo",
            task_index=case["replica_id"],
            task_name=case["task"],
            native_task=case["runtime_task"],
            max_episode_steps=official.TASK_HORIZONS[case["task"]],
            case=case,
            panel_sha256="a" * 64,
        ),
    )


def test_complete_catalog_and_every_case_validate():
    cases = list(official.case_specs())
    assert len(cases) == len({c["case_id"] for c in cases}) == 2100
    assert set(Counter(c["task"] for c in cases).values()) == {50}
    assert len(official.TASK_HORIZONS) == 42
    assert {name: len(tasks) for name, tasks in official.DIMENSIONS.items()} == {
        "generalization": 12,
        "open": 8,
        "memory": 6,
        "precision": 8,
        "long_horizon": 8,
    }
    for case in cases:
        validate_robodojo_task(task_for(case))
    tasks = RoboDojoBenchmark().load_tasks(dict(panel="official", seed=0))
    assert len({t.task_id for t in tasks}) == 2100
    assert [t.metadata["robotics"]["case"] for t in tasks] == cases


def test_generalization_transition_restarts_variant_layouts_only():
    before = official.case_spec(0, 24, 0)
    after = official.case_spec(0, 25, 0)
    assert (before["runtime_task"], before["layout_id"]) == ("stack_bowls", 24)
    assert (after["runtime_task"], after["layout_id"]) == ("stack_bowls_random", 0)
    assert after["rollout_index"] == 25
    assert after["policy_rng_seed"] == before["policy_rng_seed"] == 0
    assert official.case_spec(12, 49, 0)["layout_id"] == 49


@pytest.mark.parametrize(
    "field,value",
    [
        ("layout_id", 25),
        ("runtime_task", "stack_bowls"),
        ("policy_rng_seed", 1),
        ("eval_seed", True),
        ("replica_id", False),
    ],
)
def test_tampered_variant_case_is_rejected(field, value):
    case = copy.deepcopy(official.case_spec(0, 25, 0))
    case[field] = value
    with pytest.raises(ValueError):
        validate_robodojo_task(task_for(case))


def test_competition_support_files_are_verified_once_per_manifest(
    tmp_path, monkeypatch
):
    files = tmp_path / "Assets/Traj/RoboDojo/play_tic_tac_toe"
    files.mkdir(parents=True)
    for i in range(4):
        for j in range(9):
            (files / f"{i}_{j}.pkl").write_bytes(b"opaque; do not deserialize")
    layout = tmp_path / "layout.json"
    layout.write_text("{}")
    measured = []
    original = panels.file_record
    monkeypatch.setattr(
        panels,
        "file_record",
        lambda source, path: (measured.append(path), original(source, path))[1],
    )
    records = {}
    first = panels._candidate(tmp_path, "play_tic_tac_toe", 0, 0, layout, records)
    second = panels._candidate(tmp_path, "play_tic_tac_toe", 0, 1, layout, records)
    assert len(first["native_support_trajectories"]) == 36
    assert first["native_support_trajectories"] == second["native_support_trajectories"]
    assert len([p for p in measured if p.suffix == ".pkl"]) == 36
