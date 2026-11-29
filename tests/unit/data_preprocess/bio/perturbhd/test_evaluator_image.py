from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from alphadiana.scorer.bio import (
    EvaluationSandboxUnavailable,
    load_packaged_bio_grading_config,
)
from alphadiana.data_preprocess.bio.perturbhd import (
    PerturbHDCandidateIndex,
    PerturbHDEvaluatorBuildManifest,
    PerturbHDTaskContract,
    build_evaluator_image,
    file_digest,
    load_contract,
)
from alphadiana.data_preprocess.bio.perturbhd.source_and_splits import write_json_atomic

FIXTURES = Path(__file__).with_name("fixtures")


def test_unavailable_container_runtime_emits_inconclusive_image_report(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)

    report = build_evaluator_image(
        unit_root,
        base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
        base_image_license_id="PSF-2.0",
        image_name="localhost/perturbhd-evaluator:test",
        output_root=tmp_path / "output",
        podman=str(tmp_path / "missing-podman"),
    )

    assert report.status == "inconclusive"
    assert report.reason_code == "runtime_unavailable"
    generation = tmp_path / "output" / "evaluator-image"
    assert not (generation / "evaluator_binding.json").exists()
    assert (generation / "evaluator_image_report.json").is_file()
    assert not tuple((tmp_path / "output").glob(".perturbhd-image-*"))

    payload = report.model_dump(mode="json")
    payload["base_image_digest"] = f"sha256:{'b' * 64}"
    with pytest.raises(ValueError, match="base evaluator image digest"):
        type(report).model_validate(payload)


def test_missing_labels_publish_a_sanitized_inconclusive_report(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)
    (unit_root / "private" / "labels.parquet").unlink()

    report = build_evaluator_image(
        unit_root,
        base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
        base_image_license_id="PSF-2.0",
        image_name="localhost/perturbhd-evaluator:test",
        output_root=tmp_path / "output",
        podman=str(tmp_path / "missing-podman"),
    )

    assert report.status == "inconclusive"
    assert report.reason_code == "protected_labels_missing"
    serialized = report.model_dump_json()
    assert str(unit_root) not in serialized
    assert (tmp_path / "output" / "evaluator-image" / "evaluator_image_report.json").is_file()


def test_fifo_labels_are_rejected_without_blocking(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)
    labels = unit_root / "private" / "labels.parquet"
    labels.unlink()
    os.mkfifo(labels)

    report = build_evaluator_image(
        unit_root,
        base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
        base_image_license_id="PSF-2.0",
        image_name="localhost/perturbhd-evaluator:test",
        output_root=tmp_path / "output",
        podman=str(tmp_path / "missing-podman"),
    )

    assert report.status == "failed"
    assert report.reason_code == "protected_labels_invalid"


def test_missing_parquet_engine_publishes_sanitized_inconclusive_report(
    tmp_path: Path,
) -> None:
    unit_root = _unit_root(tmp_path)

    with patch("pyarrow.parquet.read_table", side_effect=ImportError("private engine detail")):
        report = build_evaluator_image(
            unit_root,
            base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
            podman=str(tmp_path / "missing-podman"),
        )

    assert report.status == "inconclusive"
    assert report.reason_code == "protected_bundle_runtime_unavailable"
    assert "private engine detail" not in report.model_dump_json()


def test_symlinked_private_directory_is_rejected_without_path_leak(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)
    protected = unit_root / "private"
    outside = tmp_path / "secret-protected"
    protected.rename(outside)
    protected.symlink_to(outside, target_is_directory=True)

    with pytest.raises(FileNotFoundError, match="missing or unsafe") as caught:
        build_evaluator_image(
            unit_root,
            base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
            podman=str(tmp_path / "missing-podman"),
        )

    assert str(outside) not in str(caught.value)


def test_protected_context_cleanup_failure_blocks_report_publication(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.evaluator_image._remove_protected_context",
            side_effect=RuntimeError("cleanup failed"),
        ),
        pytest.raises(RuntimeError, match="cleanup failed"),
    ):
        build_evaluator_image(
            unit_root,
            base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
            podman=str(tmp_path / "missing-podman"),
        )

    assert not (tmp_path / "output" / "evaluator-image").exists()
    for path in (tmp_path / "output").glob(".perturbhd-image-*"):
        shutil.rmtree(path)


def test_evaluator_image_requires_digest_pinned_base(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="base evaluator image"):
        build_evaluator_image(
            tmp_path,
            base_image="localhost/mutable:latest",
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
        )


@pytest.mark.parametrize("license_id", ["unknown", "NOASSERTION", "n/a", "tbd"])
def test_evaluator_image_rejects_placeholder_base_license(
    tmp_path: Path,
    license_id: str,
) -> None:
    with pytest.raises(ValueError, match="license must be reviewed"):
        build_evaluator_image(
            tmp_path,
            base_image=f"localhost/base@sha256:{'a' * 64}",
            base_image_license_id=license_id,
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
        )


def test_smoke_runtime_outage_is_inconclusive(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)
    contract = load_contract(
        unit_root / "public" / "task_contract.json",
        PerturbHDTaskContract,
    )
    manifest = load_contract(
        unit_root / "private" / "evaluator_build_manifest.json",
        PerturbHDEvaluatorBuildManifest,
    )
    from alphadiana.data_preprocess.bio.perturbhd.evaluator_image import (
        canonical_grader_bundle_digest,
    )

    digest = f"sha256:{'d' * 64}"
    inspection = json.dumps(
        [
            {
                "Digest": digest,
                "Config": {
                    "Labels": {
                        "org.alphaapollo.perturbhd.unit-id": contract.unit_id,
                        "org.alphaapollo.perturbhd.evaluator-contract-digest": (
                            contract.evaluator_contract_digest
                        ),
                        "org.alphaapollo.perturbhd.evaluator-build-manifest-digest": (
                            manifest.digest
                        ),
                        "org.alphaapollo.perturbhd.grader-bundle-digest": (
                            canonical_grader_bundle_digest()
                        ),
                        "org.alphaapollo.perturbhd.grading-config-digest": (
                            load_packaged_bio_grading_config().digest
                        ),
                    }
                },
            }
        ]
    )
    base_image = f"localhost/alphaapollo-base@sha256:{'a' * 64}"

    def podman_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[1:3] == ["image", "inspect"] and command[-1] == base_image:
            stdout = json.dumps(
                [
                    {
                        "Digest": f"sha256:{'a' * 64}",
                        "Config": {"Labels": {"org.opencontainers.image.licenses": "PSF-2.0"}},
                    }
                ]
            )
        elif command[1:3] == ["image", "inspect"]:
            stdout = inspection
        else:
            stdout = ""
        return subprocess.CompletedProcess(command, returncode=0, stdout=stdout)

    with (
        patch("subprocess.run", side_effect=podman_run),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.evaluator_image.run_aggregate",
            side_effect=EvaluationSandboxUnavailable("private runtime detail"),
        ),
    ):
        report = build_evaluator_image(
            unit_root,
            base_image=base_image,
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
        )

    assert report.status == "inconclusive"
    assert report.reason_code == "smoke_runtime_unavailable"
    assert "private runtime detail" not in report.model_dump_json()


@pytest.mark.parametrize(
    ("failed_operation", "reason_code"),
    (("build", "runtime_unavailable"), ("inspect", "inspect_unavailable")),
)
def test_podman_exit_125_is_inconclusive_during_image_preflight(
    tmp_path: Path,
    failed_operation: str,
    reason_code: str,
) -> None:
    unit_root = _unit_root(tmp_path)
    base_image = f"localhost/alphaapollo-base@sha256:{'a' * 64}"

    def podman_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[1:3] == ["image", "inspect"] and command[-1] == base_image:
            stdout = json.dumps(
                [
                    {
                        "Digest": f"sha256:{'a' * 64}",
                        "Config": {"Labels": {"org.opencontainers.image.licenses": "PSF-2.0"}},
                    }
                ]
            )
            return subprocess.CompletedProcess(command, returncode=0, stdout=stdout)
        if command[1] == "build":
            return subprocess.CompletedProcess(
                command,
                returncode=125 if failed_operation == "build" else 0,
                stdout="",
            )
        assert command[1:3] == ["image", "inspect"]
        return subprocess.CompletedProcess(command, returncode=125, stdout="")

    with patch("subprocess.run", side_effect=podman_run):
        report = build_evaluator_image(
            unit_root,
            base_image=base_image,
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
        )

    assert report.status == "inconclusive"
    assert report.reason_code == reason_code


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("split_manifest_digest", f"sha256:{'a' * 64}"),
        ("source_registry_digest", f"sha256:{'c' * 64}"),
        ("row_count", 1),
    ),
)
def test_evaluator_image_rejects_build_manifest_lineage_mutations(
    tmp_path: Path,
    field: str,
    value: str | int,
) -> None:
    unit_root = _unit_root(tmp_path)
    manifest_path = unit_root / "private" / "evaluator_build_manifest.json"
    manifest = load_contract(manifest_path, PerturbHDEvaluatorBuildManifest)
    write_json_atomic(manifest_path, manifest.model_copy(update={field: value}))

    with pytest.raises(ValueError, match="inputs do not agree"):
        build_evaluator_image(
            unit_root,
            base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
            podman=str(tmp_path / "missing-podman"),
        )


def test_evaluator_image_validates_task_package_lineage(tmp_path: Path) -> None:
    unit_root = _unit_root(tmp_path)
    contract_path = unit_root / "public" / "task_contract.json"
    manifest_path = unit_root / "private" / "evaluator_build_manifest.json"
    contract = load_contract(contract_path, PerturbHDTaskContract)
    manifest = load_contract(manifest_path, PerturbHDEvaluatorBuildManifest)
    mutated = contract.model_copy(update={"task_package_digest": f"sha256:{'f' * 64}"})
    write_json_atomic(contract_path, mutated)
    write_json_atomic(
        manifest_path,
        manifest.model_copy(update={"task_contract_digest": mutated.digest}),
    )

    with pytest.raises(ValueError, match="TaskPackage digest"):
        build_evaluator_image(
            unit_root,
            base_image=f"localhost/alphaapollo-base@sha256:{'a' * 64}",
            base_image_license_id="PSF-2.0",
            image_name="localhost/perturbhd-evaluator:test",
            output_root=tmp_path / "output",
            podman=str(tmp_path / "missing-podman"),
        )


def _unit_root(tmp_path: Path) -> Path:
    import pyarrow as pa
    import pyarrow.parquet as parquet

    root = tmp_path / "unit"
    public = root / "public"
    private = root / "private"
    public.mkdir(parents=True)
    private.mkdir(parents=True)
    shutil.copy(FIXTURES / "task_contract_v1.json", public / "task_contract.json")
    shutil.copy(FIXTURES / "candidate_index_v1.json", public / "candidate_index.json")
    contract = load_contract(public / "task_contract.json", PerturbHDTaskContract)
    index = load_contract(public / "candidate_index.json", PerturbHDCandidateIndex)
    labels = pa.table(
        {
            "pert": [row.pert for row in index.rows],
            "pheno": [row.pheno for row in index.rows],
            "hit": [row.position % 2 == 0 for row in index.rows],
        }
    )
    parquet.write_table(labels, private / "labels.parquet")
    effects = pa.table(
        {
            "pert": [row.pert for row in index.rows],
            "pheno": [row.pheno for row in index.rows],
            "mean": [0.0 for _ in index.rows],
            "mean_diff": [0.0 for _ in index.rows],
        }
    )
    parquet.write_table(effects, private / "effects.parquet")
    manifest = PerturbHDEvaluatorBuildManifest(
        unit_id=contract.unit_id,
        task_contract_digest=contract.digest,
        candidate_index_digest=index.digest,
        split_manifest_digest=contract.split_manifest_digest,
        source_registry_digest=contract.source_registry_digest,
        evaluator_contract_digest=contract.evaluator_contract_digest,
        effects_digest=file_digest(private / "effects.parquet"),
        labels_digest=file_digest(private / "labels.parquet"),
        row_count=len(index.rows),
    )
    write_json_atomic(private / "evaluator_build_manifest.json", manifest)
    return root
