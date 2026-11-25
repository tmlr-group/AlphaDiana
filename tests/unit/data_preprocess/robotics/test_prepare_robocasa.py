"""Task catalogs preserve official metadata and refuse obsolete fixed scenes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from alphadiana.data_preprocess import OutputFormat, read_prepared, read_records
from alphadiana.data_preprocess.robotics.generate_robocasa_snapshot import write_catalog
from alphadiana.data_preprocess.robotics.prepare_robocasa import (
    ENVIRONMENT_VERSION,
    ROBOCASA_REVISION,
    ROBOSUITE_REVISION,
    prepare,
)

# Constructed metadata fixtures; these do not certify native reset behavior.
ROWS = [
    {
        "id": "CoffeeSetupMug",
        "task_name": "CoffeeSetupMug",
        "suite": "atomic_seen",
        "horizon": 1200,
    },
    {
        "id": "ArrangeBreadBasket",
        "task_name": "ArrangeBreadBasket",
        "suite": "composite_unseen",
        "horizon": 4350,
    },
]


def catalog(tmp_path):
    path = tmp_path / "catalog.jsonl"
    write_catalog(path, ROWS, "a" * 64)
    return path


def build(tmp_path, path, **kwargs):
    return prepare(
        environment_version=ENVIRONMENT_VERSION,
        suite="all",
        source_revision=ROBOCASA_REVISION,
        data_source=str(path),
        output_root=tmp_path / "prepared",
        output_format=OutputFormat.JSONL,
        **kwargs,
    )


def test_one_row_per_task_and_reset_owned_instruction(tmp_path: Path):
    prepared = build(tmp_path, catalog(tmp_path))
    public = read_records(prepared.public_splits["train"])
    rows = read_prepared("robocasa365_all", "v1", tmp_path / "prepared", split="train")
    assert len(public) == len(rows) == 2
    assert rows[0].statement == "CoffeeSetupMug"
    payload = rows[0].env_payload
    assert payload == {
        "benchmark": "robocasa",
        "environment_version": ENVIRONMENT_VERSION,
        "protocol": "openpi",
        "action_format": "robocasa365_12d",
        "source_revision": ROBOCASA_REVISION,
        "robosuite_revision": ROBOSUITE_REVISION,
        "suite": "atomic_seen",
        "task_name": "CoffeeSetupMug",
        "task_order_index": 0,
        "task_index": 0,
        "split": "pretrain",
        "max_episode_steps": 1200,
    }
    assert "env_payload" not in public[0]
    assert "answer" not in public[0]
    assert rows[0].builder_version == "5"


def test_diagnostic_horizon_extension_preserves_official_catalog(tmp_path: Path):
    build(tmp_path, catalog(tmp_path), extra_episode_steps=1000, scene_split="target")
    rows = read_prepared("robocasa365_all", "v1", tmp_path / "prepared", split="train")
    assert [row.env_payload["max_episode_steps"] for row in rows] == [2200, 5350]
    assert all(row.env_payload["extra_episode_steps"] == 1000 for row in rows)
    assert all(row.env_payload["split"] == "target" for row in rows)


@pytest.mark.parametrize("extra", [-1, True, 1.5, "1000"])
def test_invalid_horizon_extension_fails_before_build(tmp_path, extra):
    with pytest.raises(ValueError, match="extra_episode_steps"):
        build(tmp_path, catalog(tmp_path), extra_episode_steps=extra)
    assert not (tmp_path / "prepared").exists()


def test_target_split_is_explicit_and_fingerprinted(tmp_path: Path):
    path = catalog(tmp_path)
    build(tmp_path, path, scene_split="target")
    rows = read_prepared("robocasa365_all", "v1", tmp_path / "prepared", split="train")
    assert rows[0].env_payload["split"] == "target"


def test_catalog_tampering_fails_before_build(tmp_path: Path):
    path = catalog(tmp_path)
    path.write_text(path.read_text().replace("1200", "1201"))
    with pytest.raises(ValueError, match="content digest"):
        build(tmp_path, path)
    assert not (tmp_path / "prepared").exists()


@pytest.mark.parametrize("version", [None, 2, "3", 4])
def test_legacy_or_invalid_protocol_requires_regeneration(tmp_path: Path, version):
    path = catalog(tmp_path)
    sidecar = path.with_suffix(".meta.json")
    meta = json.loads(sidecar.read_text())
    meta["protocol"]["version"] = version
    sidecar.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="regenerate"):
        build(tmp_path, path)


def test_pin_mismatch_cannot_be_published(tmp_path: Path):
    path = catalog(tmp_path)
    sidecar = path.with_suffix(".meta.json")
    meta = json.loads(sidecar.read_text())
    meta["upstream_pins"]["robocasa"] = "a" * 40
    sidecar.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="upstream pins"):
        build(tmp_path, path)


@pytest.mark.parametrize(
    "change",
    [
        {"layout_id": 1},
        {"simulator_seed": 42},
        {"horizon": True},
        {"id": "CoffeeSetupMug-000"},
        {"suite": "unknown"},
    ],
)
def test_invalid_or_legacy_rows_are_rejected(tmp_path: Path, change):
    rows = [{**ROWS[0], **change}]
    with pytest.raises(ValueError):
        write_catalog(tmp_path / "invalid.jsonl", rows, "a" * 64)


def test_duplicate_tasks_fail(tmp_path: Path):
    with pytest.raises(ValueError, match="duplicate task"):
        write_catalog(tmp_path / "invalid.jsonl", [ROWS[0], ROWS[0]], "a" * 64)


def test_catalog_order_defines_task_indexes_without_alphabetical_sort(tmp_path: Path):
    rows = [
        {"id": name, "task_name": name, "suite": "atomic_seen", "horizon": 450}
        for name in ("ZTask", "ATask", "MTask")
    ]
    path = tmp_path / "catalog.jsonl"
    write_catalog(path, rows, "a" * 64)
    build(tmp_path, path)
    prepared = read_prepared("robocasa365_all", "v1", tmp_path / "prepared", split="train")
    assert [(row.env_payload["task_name"], row.env_payload["task_index"]) for row in prepared] == [
        ("ZTask", 0),
        ("ATask", 1),
        ("MTask", 2),
    ]
