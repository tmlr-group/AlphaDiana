"""Catalog identities and configuration boundaries; no simulator is required."""

import json
import re
import subprocess
import sys
from collections import Counter
from importlib.resources import files

import pytest

from alphadiana.benchmarks.robotics.benchmark import (
    LIBEROPRO_SUITES,
    LiberoProBenchmark,
    RoboCasaBenchmark,
)


def test_libero_catalog_has_all_published_cells_in_upstream_order():
    tasks = LiberoProBenchmark().load_tasks({})
    assert len(tasks) == len({task.task_id for task in tasks}) == 160
    identities = [task.metadata["robotics"] for task in tasks]
    assert list(dict.fromkeys(row["suite"] for row in identities)) == list(
        LIBEROPRO_SUITES
    )
    assert Counter(row["suite"] for row in identities) == dict.fromkeys(
        LIBEROPRO_SUITES, 10
    )
    for suite in LIBEROPRO_SUITES:
        assert [
            row["task_index"] for row in identities if row["suite"] == suite
        ] == list(range(10))
    first = dict(identities[0])
    assert set(first.pop("asset_sha256")) == {"bddl", "init_states"}
    assert first == {
        "benchmark": "liberopro",
        "suite": "libero_goal_object",
        "task_index": 0,
        "task_name": "open_the_middle_drawer_of_the_cabinet",
        "horizon": 300,
        "seed": 7,
        "episode_count": 1,
        "episode_index": 0,
    }
    assert tasks[0].metadata["category"] == "object"
    horizons = {(row["suite"].rsplit("_", 1)[0], row["horizon"]) for row in identities}
    assert horizons == {
        ("libero_goal", 300),
        ("libero_spatial", 220),
        ("libero_10", 520),
        ("libero_object", 280),
    }
    assert all(task.ground_truth is True for task in tasks)
    assert all("instruction" not in row for row in identities)
    assert LiberoProBenchmark().default_scorer() == "native_episode"


def test_every_libero_task_pins_its_bddl_and_initial_states():
    from alphadiana.benchmarks.robotics._catalogs import catalog_bytes

    assets_text = (
        files("alphadiana.benchmarks.robotics")
        .joinpath("liberopro_assets.jsonl")
        .read_text(encoding="utf-8")
    )
    assets = [json.loads(line) for line in assets_text.splitlines()]
    catalog = [
        json.loads(line)
        for line in catalog_bytes("liberopro_task_catalog.jsonl").decode("utf-8").splitlines()
    ]
    # Exactly one digest pair per catalog task, in catalog order.
    assert [(row["suite"], row["task_index"]) for row in assets] == [
        (row["suite"], row["task_index"]) for row in catalog
    ]
    for row in assets:
        assert set(row["asset_sha256"]) == {"bddl", "init_states"}
        assert all(
            re.fullmatch(r"[0-9a-f]{64}", digest)
            for digest in row["asset_sha256"].values()
        )


def test_libero_subset_keeps_catalog_order():
    config = {
        "suites": ["libero_10_task", "libero_goal_swap"],
        "task_indices": [9, 1],
        "seed": 42,
    }
    tasks = LiberoProBenchmark().load_tasks(config)
    assert [task.task_id for task in tasks] == [
        f"liberopro-{suite}-task-{index:03d}-seed-42-episode-000"
        for suite in ("libero_goal_swap", "libero_10_task")
        for index in (1, 9)
    ]
    assert [task.metadata["category"] for task in tasks] == ["swap"] * 2 + ["task"] * 2


def test_episodes_expand_each_task_into_an_ordered_stream():
    tasks = LiberoProBenchmark().load_tasks(
        {"suites": ["libero_10_task"], "task_indices": [0, 1], "episodes": 3}
    )
    assert [task.task_id for task in tasks] == [
        f"liberopro-libero_10_task-task-{index:03d}-seed-7-episode-{episode:03d}"
        for index in (0, 1)
        for episode in range(3)
    ]
    assert [task.metadata["robotics"]["episode_index"] for task in tasks] == [
        0,
        1,
        2,
    ] * 2
    assert {task.metadata["robotics"]["episode_count"] for task in tasks} == {3}
    robocasa = RoboCasaBenchmark().load_tasks(
        {"task_names": ["CloseFridge"], "episodes": 2}
    )
    assert [task.task_id for task in robocasa] == [
        "robocasa-CloseFridge-pretrain-seed-7-episode-000",
        "robocasa-CloseFridge-pretrain-seed-7-episode-001",
    ]


def test_robocasa_catalog_has_official_target50_groups_and_horizons():
    tasks = RoboCasaBenchmark().load_tasks({})
    assert len(tasks) == len({task.task_id for task in tasks}) == 50
    identities = [task.metadata["robotics"] for task in tasks]
    assert Counter(row["suite"] for row in identities) == {
        "atomic_seen": 18,
        "composite_seen": 16,
        "composite_unseen": 16,
    }
    assert identities[0] == {
        "benchmark": "robocasa",
        "task_name": "CloseBlenderLid",
        "suite": "atomic_seen",
        "horizon": 900,
        "seed": 7,
        "split": "pretrain",
        "episode_count": 1,
        "episode_index": 0,
    }
    assert tasks[0].metadata["category"] == "atomic_seen"
    assert identities[-1]["task_name"] == "WeighIngredients"
    assert identities[-1]["horizon"] == 3000
    assert all(type(row["horizon"]) is int and row["horizon"] > 0 for row in identities)
    assert RoboCasaBenchmark().default_scorer() == "native_episode"


def test_robocasa_names_groups_and_scene_split_are_distinct():
    selected = RoboCasaBenchmark().load_tasks(
        {
            "task_names": ["WeighIngredients", "CloseFridge"],
            "split": "target",
            "seed": 0,
        }
    )
    assert [task.task_id for task in selected] == [
        "robocasa-CloseFridge-target-seed-0-episode-000",
        "robocasa-WeighIngredients-target-seed-0-episode-000",
    ]
    grouped = RoboCasaBenchmark().load_tasks(
        {"task_groups": ["composite_unseen", "atomic_seen"]}
    )
    assert len(grouped) == 34
    assert grouped[0].metadata["robotics"]["suite"] == "atomic_seen"
    assert len(RoboCasaBenchmark().load_tasks({"task_groups": ["target50"]})) == 50
    assert (
        selected[0].task_id
        != RoboCasaBenchmark().load_tasks({"task_names": ["CloseFridge"]})[0].task_id
    )


@pytest.mark.parametrize("benchmark", [LiberoProBenchmark, RoboCasaBenchmark])
@pytest.mark.parametrize(
    "config,match",
    [
        (None, "mapping"),
        ({"seed": True}, "seed"),
        ({"seed": -1}, "seed"),
        ({"seed": 2**32}, "seed"),
        ({"seed": "7"}, "seed"),
        ({"episode_index": 0}, "Unsupported"),
        ({"episodes": 0}, "episodes"),
        ({"episodes": True}, "episodes"),
        ({"episodes": "3"}, "episodes"),
        ({"initial_state_index": 0}, "Unsupported"),
    ],
)
def test_common_execution_contract_rejects_unsupported_values(benchmark, config, match):
    with pytest.raises(ValueError, match=match):
        benchmark().load_tasks(config)


@pytest.mark.parametrize(
    "config,match",
    [
        ({"suites": []}, "nonempty"),
        ({"suites": "libero_10_task"}, "list"),
        ({"suites": ["libero_10_env"]}, "Unknown"),
        ({"suites": ["libero_10_task", "libero_10_task"]}, "duplicate"),
        ({"task_indices": [0, 0]}, "duplicate"),
        ({"task_indices": [10]}, "Unknown"),
        ({"task_indices": [True]}, "int"),
        ({"task_indices": []}, "nonempty"),
        ({"episodes": 51}, "1..50"),
    ],
)
def test_libero_rejects_invalid_selections(config, match):
    with pytest.raises(ValueError, match=match):
        LiberoProBenchmark().load_tasks(config)


@pytest.mark.parametrize(
    "config,match",
    [
        ({"task_names": []}, "nonempty"),
        ({"task_names": ["NoSuchTask"]}, "Unknown"),
        ({"task_names": ["CloseFridge", "CloseFridge"]}, "duplicate"),
        ({"task_groups": ["target50", "atomic_seen"]}, "already contains"),
        ({"task_groups": ["target50", "target50"]}, "duplicate"),
        ({"task_groups": ["atomic_unseen"]}, "Unknown"),
        ({"task_groups": [], "task_names": ["CloseFridge"]}, "not both"),
        ({"split": "all"}, "split"),
    ],
)
def test_robocasa_rejects_invalid_selections(config, match):
    with pytest.raises(ValueError, match=match):
        RoboCasaBenchmark().load_tasks(config)


def test_catalogs_load_with_optional_runtimes_blocked():
    code = """
import importlib.abc
import json
import sys
class RejectOptional(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"numpy", "torch", "scipy", "mujoco", "robocasa", "libero", "vla_eval", "openpi", "datasets"}:
            raise AssertionError(f"optional dependency imported: {fullname}")
sys.meta_path.insert(0, RejectOptional())
from alphadiana.benchmarks.robotics.benchmark import LiberoProBenchmark, RoboCasaBenchmark
print(json.dumps([len(LiberoProBenchmark().load_tasks({})), len(RoboCasaBenchmark().load_tasks({}))]))
"""
    result = subprocess.run(
        [sys.executable, "-c", code], text=True, capture_output=True, check=True
    )
    assert json.loads(result.stdout) == [160, 50]


def test_libero_explicit_initial_state_and_extended_budget_keep_stream_identity():
    benchmark = LiberoProBenchmark()
    base = {"suites": ["libero_spatial_task"], "task_indices": [7], "seed": 2}
    original = benchmark.load_tasks(base)[0]
    configured = benchmark.load_tasks(
        {**base, "initial_state_start": 2, "extra_episode_steps": 1000}
    )[0]
    episode = configured.metadata["robotics"]
    assert episode["horizon"] == 1220
    assert episode["initial_state_start"] == 2
    assert episode["episode_index"] == 0
    assert episode["seed"] == 2
    assert configured.task_id != original.task_id
    assert "initial_state_start" not in original.metadata["robotics"]
    assert original.metadata["robotics"]["horizon"] == 220
    assert (
        benchmark.load_tasks(
            {**base, "initial_state_start": 0, "extra_episode_steps": 0}
        )[0]
        == original
    )


@pytest.mark.parametrize(
    "config,match",
    [
        ({"initial_state_start": True}, "initial_state_start"),
        ({"initial_state_start": -1}, "initial_state_start"),
        ({"initial_state_start": 50}, "initial_state_start"),
        ({"initial_state_start": 49, "episodes": 2}, "initial_state_start"),
        ({"initial_state_start": 1.5}, "initial_state_start"),
        ({"extra_episode_steps": True}, "extra_episode_steps"),
        ({"extra_episode_steps": -1}, "extra_episode_steps"),
        ({"extra_episode_steps": "1000"}, "extra_episode_steps"),
    ],
)
def test_libero_explicit_protocol_rejects_invalid_values(config, match):
    with pytest.raises(ValueError, match=match):
        LiberoProBenchmark().load_tasks(config)


ISSUE613_ROBOCASA_REVISION = "921c9a5736a8d0ea5589657898aadcfa55a6a195"


def test_robocasa_issue647_subset_keeps_native_per_task_horizons():
    names = {
        "OpenCabinet": ("atomic_seen", 2050),
        "PickPlaceDrawerToCounter": ("atomic_seen", 1750),
        "SetUpCuttingStation": ("composite_seen", 3400),
        "WashLettuce": ("composite_seen", 2650),
        "ArrangeTea": ("composite_unseen", 3250),
        "CuttingToolSelection": ("composite_unseen", 2200),
    }
    tasks = RoboCasaBenchmark().load_tasks(
        {
            "task_names": list(names),
            "source_revision": ISSUE613_ROBOCASA_REVISION,
            "extra_episode_steps": 1000,
            "split": "target",
            "seed": 2,
        }
    )
    assert len(tasks) == len({task.task_id for task in tasks}) == 6
    for task in tasks:
        raw = task.metadata["robotics"]
        assert (raw["suite"], raw["horizon"]) == names[raw["task_name"]]
        assert raw["source_revision"] == ISSUE613_ROBOCASA_REVISION
        assert raw["seed"] == 2 and raw["episode_index"] == 0
        assert raw["extra_episode_steps"] == 1000 and raw["split"] == "target"


@pytest.mark.parametrize("value", [True, -1, 1.5, "1000", None])
def test_robocasa_extra_steps_rejects_invalid_values(value):
    with pytest.raises(ValueError, match="extra_episode_steps"):
        RoboCasaBenchmark().load_tasks({"extra_episode_steps": value})


@pytest.mark.parametrize("value", [True, "", "0" * 40, None])
def test_robocasa_only_accepts_explicit_supported_catalog_revisions(value):
    with pytest.raises(ValueError, match="source_revision"):
        RoboCasaBenchmark().load_tasks({"source_revision": value})
