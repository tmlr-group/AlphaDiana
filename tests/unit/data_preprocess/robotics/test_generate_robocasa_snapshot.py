"""CPU-only catalog extraction and measured source provenance."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from alphacore_cli.evaluation import data_robotics_generate_robocasa_snapshot as cli

from alphadiana.data_preprocess.robotics import generate_robocasa_snapshot as gen
from alphadiana.data_preprocess.robotics.prepare_robocasa import _snapshot_rows


def registry_source():
    suites = {
        "atomic_seen": [f"Atomic{i}" for i in reversed(range(18))],
        "composite_seen": [f"Seen{i}" for i in range(16)],
        "composite_unseen": [f"Unseen{i}" for i in range(16)],
    }
    composite = dict.fromkeys(
        suites["composite_seen"] + suites["composite_unseen"], {"horizon": 1350}
    )
    # Import raises if accidentally executed; extraction must use syntax only.
    return (
        "raise RuntimeError('simulator must never import')\n"
        f"TARGET_TASKS = {suites!r}\n"
        "TASK_SET_REGISTRY = dict(target50=TARGET_TASKS['atomic_seen'] + "
        "TARGET_TASKS['composite_seen'] + TARGET_TASKS['composite_unseen'])\n"
        f"ATOMIC_TASK_DATASETS = {dict.fromkeys(suites['atomic_seen'], {'horizon': 450})!r}\n"
        f"COMPOSITE_TASK_DATASETS = {composite!r}\n"
    ).encode()


def test_registry_extraction_never_imports_simulator():
    rows = gen._registry_rows(registry_source())
    assert len(rows) == 50
    assert [row["task_name"] for row in rows[:18]] == [f"Atomic{i}" for i in reversed(range(18))]
    assert rows[0]["horizon"] == 450
    assert all(set(row) == {"id", "task_name", "suite", "horizon"} for row in rows)


def test_incomplete_official_task_set_is_rejected():
    content = registry_source().replace(b"'Atomic17', ", b"")
    with pytest.raises(ValueError, match="18/16/16"):
        gen._registry_rows(content)


def test_source_revision_and_dirty_tree_are_checked(tmp_path: Path, monkeypatch):
    source = tmp_path / "source"
    registry = source / gen._REGISTRY
    registry.parent.mkdir(parents=True)
    registry.write_bytes(registry_source())
    monkeypatch.setattr(subprocess, "check_output", lambda args: b"wrong\n")
    with pytest.raises(ValueError, match="source revision"):
        gen.generate_rows(source)
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda args: gen.ROBOCASA_REVISION.encode() if args[-1] == "HEAD" else b" M registry.py",
    )
    with pytest.raises(ValueError, match="clean tracked source"):
        gen.generate_rows(source)


def test_catalog_digest_roundtrip_and_source_check(tmp_path: Path, monkeypatch):
    rows = gen._registry_rows(registry_source())
    output = tmp_path / "catalog.jsonl"
    gen.write_catalog(output, rows, "a" * 64)
    assert _snapshot_rows(output, "all") == rows
    monkeypatch.setattr(gen, "generate_rows", lambda source, source_revision: (rows, "a" * 64))
    assert cli.main(["--check", str(output), "--source-root", str(tmp_path)]) == 0
    altered = [dict(row) for row in rows]
    altered[0]["horizon"] += 1
    gen.write_catalog(output, altered, "a" * 64)
    with pytest.raises(ValueError, match="official source registry"):
        cli.main(["--check", str(output), "--source-root", str(tmp_path)])


def test_registry_file_must_match_pinned_git_blob(tmp_path: Path, monkeypatch):
    source = tmp_path / "source"
    registry = source / gen._REGISTRY
    registry.parent.mkdir(parents=True)
    registry.write_bytes(registry_source())

    def git(args):
        if args[-1] == "HEAD":
            return gen.ROBOCASA_REVISION.encode()
        if args[-1] == "--untracked-files=no":
            return b""
        return b"not the tracked registry"

    monkeypatch.setattr(subprocess, "check_output", git)
    with pytest.raises(ValueError, match="pinned Git blob"):
        gen.generate_rows(source)


def test_check_rejects_false_source_registry_digest(tmp_path: Path, monkeypatch):
    rows = gen._registry_rows(registry_source())
    output = tmp_path / "catalog.jsonl"
    gen.write_catalog(output, rows, "b" * 64)
    monkeypatch.setattr(gen, "generate_rows", lambda source, source_revision: (rows, "a" * 64))
    with pytest.raises(ValueError, match="source registry digest"):
        cli.main(["--check", str(output), "--source-root", str(tmp_path)])
