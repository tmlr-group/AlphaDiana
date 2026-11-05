"""Prepared catalog authority preserves the complete historical evaluator view."""

from dataclasses import asdict
import hashlib
from importlib.resources import files
import json

import pytest

from alphadiana.benchmarks.robotics import benchmark
from alphadiana.benchmarks.robotics._catalogs import (
    PREPARED_CATALOGS,
    catalog_bytes,
    sync_legacy_views,
)


@pytest.mark.parametrize(
    "name,digest",
    [
        (
            "liberopro_task_catalog.jsonl",
            "c48ea4a57729a530cd75efad7691a37c3d0ca8b6168ed12ea976680f43d96e14",
        ),
        (
            "robocasa365_target50.jsonl",
            "99a1d9e26144edde4a0cfc08d3b0a426d2ba8a4a856c5af9830d7cf93c5eefc4",
        ),
    ],
)
def test_canonical_and_legacy_installed_resources_preserve_exact_bytes(name, digest):
    canonical = catalog_bytes(name)
    legacy = files("alphadiana.benchmarks.robotics").joinpath(name).read_bytes()
    assert canonical == legacy
    assert hashlib.sha256(canonical).hexdigest() == digest


@pytest.mark.parametrize(
    "factory,config,count,digest",
    [
        (
            benchmark.LiberoProBenchmark,
            {},
            160,
            "a579aae2efc388cfb61024682d4c83333d210d5b957f84eef6f4e1df4f590347",
        ),
        (
            benchmark.LiberoProBenchmark,
            {
                "suites": ["libero_10_task", "libero_goal_swap"],
                "task_indices": [9, 1],
                "seed": 42,
                "episodes": 3,
            },
            12,
            "49cd0d47f6768919980b0503fefd8c55095fa413ba800f4f0508c9aa0dbd0c8a",
        ),
        (
            benchmark.RoboCasaBenchmark,
            {},
            50,
            "627a96223da5bc059dbae2aea099ef743c1496da1c3c4524c90adbe6d7a77949",
        ),
        (
            benchmark.RoboCasaBenchmark,
            {
                "task_names": ["WeighIngredients", "CloseFridge"],
                "split": "target",
                "seed": 0,
                "episodes": 2,
            },
            4,
            "611e13f9dc02c6bbe72a13af108369d6767119dc22867731ed2f33ae8f3dcef9",
        ),
    ],
)
def test_complete_task_projection_matches_frozen_1e3d_baseline(
    factory, config, count, digest
):
    tasks = factory().load_tasks(config)
    assert len(tasks) == count
    content = json.dumps(
        [asdict(task) for task in tasks],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    assert hashlib.sha256(content).hexdigest() == digest
    assert factory().default_scorer() == "native_episode"


def test_benchmark_catalog_reader_does_not_use_the_legacy_copy(monkeypatch):
    def refuse_legacy_read(*args):
        raise AssertionError("The compatibility copy is not the runtime authority")

    monkeypatch.setattr(benchmark, "files", refuse_legacy_read)
    for name in PREPARED_CATALOGS:
        assert benchmark._catalog(name) == [
            json.loads(line) for line in catalog_bytes(name).splitlines()
        ]


def test_legacy_views_are_generated_and_drift_is_refused(tmp_path):
    unrelated = tmp_path / "liberopro_assets.jsonl"
    unrelated.write_bytes(b"preserve separate asset authority\n")
    sync_legacy_views(tmp_path)
    sync_legacy_views(tmp_path, check=True)
    (tmp_path / PREPARED_CATALOGS[0]).write_bytes(b"changed\n")
    with pytest.raises(ValueError, match="differs from authority"):
        sync_legacy_views(tmp_path, check=True)
    assert unrelated.read_bytes() == b"preserve separate asset authority\n"


def test_catalog_reader_refuses_unrelated_resource():
    with pytest.raises(ValueError, match="Unknown prepared"):
        catalog_bytes("../liberopro_assets.jsonl")
