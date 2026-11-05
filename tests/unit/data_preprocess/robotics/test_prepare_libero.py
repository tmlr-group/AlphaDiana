"""Contract tests for harness-catalog LIBERO preparation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from alphacore_cli.evaluation.data_robotics_prepare_libero import main

from alphadiana.data_preprocess.robotics.protocols.libero import LIBERO_REVISION
from alphadiana.data_preprocess import read_prepared
from alphadiana.data_preprocess.robotics import prepare_libero as preparer
from alphadiana.data_preprocess.robotics._prepare_libero import catalog
from alphadiana.data_preprocess.robotics.prepare_libero import (
    LIBERO_ENVIRONMENT_VERSION,
    LIBERO_SUITES,
    PINNED_LIBERO_REVISION,
    prepare,
)


def test_public_module_exposes_only_the_preparation_contract() -> None:
    assert preparer.__all__ == [
        "LIBERO_ENVIRONMENT_VERSION",
        "LIBERO_SUITES",
        "PINNED_LIBERO_REVISION",
        "prepare",
    ]
    assert PINNED_LIBERO_REVISION == LIBERO_REVISION
    assert not hasattr(preparer, "benchmark_api")
    assert not hasattr(preparer, "require_pinned_source")


def test_packaged_catalog_has_every_official_task_once() -> None:
    counts = {suite: len(catalog.libero_rows(suite)[0]) for suite in LIBERO_SUITES}
    assert counts == {
        "libero_spatial": 10,
        "libero_object": 10,
        "libero_goal": 10,
        "libero_90": 90,
        "libero_10": 10,
    }
    digests = {catalog.libero_rows(suite)[1] for suite in LIBERO_SUITES}
    assert len(digests) == 1


def test_prepare_emits_one_row_per_catalog_task_without_a_simulator_checkout(
    tmp_path: Path,
) -> None:
    prepared = prepare(
        suite="libero_spatial",
        output_root=tmp_path / "prepared",
        output_format="jsonl",
    )

    examples = read_prepared("libero_spatial", "v2", tmp_path / "prepared")
    assert len(examples) == 10
    assert [example.env_payload["task_index"] for example in examples] == list(range(10))
    assert all(example.env_payload["initial_state_count"] >= 50 for example in examples)
    assert all("initial_state_index" not in example.env_payload for example in examples)
    assert all("demonstration_path" not in example.env_payload for example in examples)
    assert all(example.env_payload["protocol"] == "openpi" for example in examples)
    assert all(example.env_payload["action_format"] == "libero_7d" for example in examples)
    assert all(example.source_revision == PINNED_LIBERO_REVISION for example in examples)
    assert all(
        example.env_payload["environment_version"] == LIBERO_ENVIRONMENT_VERSION
        for example in examples
    )

    manifest = json.loads(prepared.manifest_path.read_text(encoding="utf-8"))
    assert manifest["data_source"] == ("libero://catalog/libero_task_catalog.jsonl/libero_spatial")
    assert manifest["source_revision"] == PINNED_LIBERO_REVISION
    assert manifest["builder_version"] == "10"


def test_environment_identity_cannot_be_relabelled(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="derived from the pinned source"):
        prepare(
            suite="libero_spatial",
            environment_version="caller-label",
            output_root=tmp_path,
        )


def test_harness_catalog_rejects_other_task_orders_before_writing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="only task_order_index=0"):
        prepare(
            suite="libero_spatial",
            task_order_index=1,
            output_root=tmp_path,
        )
    assert not list(tmp_path.iterdir())


def test_task_row_schema_cannot_use_the_legacy_dataset_version(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="dataset_version='v2'"):
        prepare(
            suite="libero_spatial",
            dataset_version="v1",
            output_root=tmp_path,
        )


def test_catalog_digest_is_enforced(tmp_path: Path) -> None:
    source = catalog.LIBERO_SNAPSHOT_PATH
    candidate = tmp_path / source.name
    candidate.write_bytes(source.read_bytes() + b"\n")
    candidate.with_suffix(".meta.json").write_bytes(source.with_suffix(".meta.json").read_bytes())

    with pytest.raises(ValueError, match="digest mismatch"):
        catalog.libero_rows("libero_spatial", candidate)


def test_catalog_runtime_pins_are_enforced(tmp_path: Path) -> None:
    source = catalog.LIBERO_SNAPSHOT_PATH
    candidate = tmp_path / source.name
    candidate.write_bytes(source.read_bytes())
    metadata = json.loads(source.with_suffix(".meta.json").read_text(encoding="utf-8"))
    metadata["upstream_pins"]["libero"] = "0" * 40
    candidate.with_suffix(".meta.json").write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(ValueError, match="pins disagree"):
        catalog.libero_rows("libero_spatial", candidate)


def test_cli_prepares_the_packaged_catalog(tmp_path: Path) -> None:
    assert (
        main(
            [
                "--suite",
                "libero_spatial",
                "--format",
                "jsonl",
                "--output-root",
                str(tmp_path / "prepared"),
            ]
        )
        == 0
    )
    assert (tmp_path / "prepared/libero_spatial/v2/manifest.json").exists()


@pytest.mark.parametrize("removed_option", ["--checkout-path", "--source-revision"])
def test_cli_rejects_source_selection_options(removed_option: str) -> None:
    with pytest.raises(SystemExit):
        main(["--suite", "libero_spatial", removed_option, "unused"])
