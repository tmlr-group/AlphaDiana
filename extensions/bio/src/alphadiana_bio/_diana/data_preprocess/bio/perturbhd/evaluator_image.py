"""Build and verify one digest-pinned protected PerturbHD evaluator image."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

import alphadiana.scorer.bio.image_entrypoint as image_entrypoint
import alphadiana.scorer.bio.metrics as metrics
import alphadiana.scorer.bio.models as models
from alphadiana.scorer.bio import (
    EvaluationSandboxUnavailable,
    PodmanEvaluationSandbox,
    RankingRow,
    RankingSubmission,
    load_packaged_bio_grading_config,
    run_aggregate,
)
from alphadiana.scorer.bio.image_entrypoint import evaluate_request
from alphadiana.data_preprocess.io import commit_directory

from .contracts import (
    PerturbHDCandidateIndex,
    PerturbHDEvaluatorBinding,
    PerturbHDEvaluatorBuildManifest,
    PerturbHDEvaluatorImageReport,
    PerturbHDTaskContract,
    reviewed_license_identifier,
)
from .source_and_splits import write_json_atomic

_IMAGE_REFERENCE = re.compile(r"^[^\s@]+@sha256:[0-9a-f]{64}$")
_IMAGE_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9./:_-]*$")
_LABELS = {
    "org.alphaapollo.perturbhd.unit-id",
    "org.alphaapollo.perturbhd.evaluator-contract-digest",
    "org.alphaapollo.perturbhd.evaluator-build-manifest-digest",
    "org.alphaapollo.perturbhd.grader-bundle-digest",
    "org.alphaapollo.perturbhd.grading-config-digest",
}
_MAX_UNIT_INPUT_BYTES = 256 * 1024 * 1024


def build_evaluator_image(
    unit_root: Path,
    *,
    base_image: str,
    base_image_license_id: str,
    image_name: str,
    output_root: Path,
    podman: str = "podman",
) -> PerturbHDEvaluatorImageReport:
    """Seal one validated private label bundle into an immutable local OCI image."""

    if _IMAGE_REFERENCE.fullmatch(base_image) is None:
        raise ValueError("base evaluator image must be pinned by sha256")
    if not reviewed_license_identifier(base_image_license_id):
        raise ValueError("base evaluator image license must be reviewed")
    if _IMAGE_NAME.fullmatch(image_name) is None or "@" in image_name:
        raise ValueError("evaluator image name is invalid")
    unit_root = Path(os.path.abspath(Path(unit_root).expanduser()))
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    contract = _read_unit_contract(
        unit_root,
        "public",
        "task_contract.json",
        PerturbHDTaskContract,
    )
    index = _read_unit_contract(
        unit_root,
        "public",
        "candidate_index.json",
        PerturbHDCandidateIndex,
    )
    build_manifest = _read_unit_contract(
        unit_root,
        "private",
        "evaluator_build_manifest.json",
        PerturbHDEvaluatorBuildManifest,
    )
    grading = load_packaged_bio_grading_config()
    contract.to_task_package(index)
    if (
        contract.digest != build_manifest.task_contract_digest
        or index.digest != build_manifest.candidate_index_digest
        or contract.evaluator_contract_digest != build_manifest.evaluator_contract_digest
        or contract.split_manifest_digest != build_manifest.split_manifest_digest
        or contract.source_registry_digest != build_manifest.source_registry_digest
        or len(index.rows) != build_manifest.row_count
        or contract.unit_id != index.unit_id
        or contract.unit_id != build_manifest.unit_id
        or contract.budget_fraction != grading.metrics.budget_fraction
        or contract.fdr_target != grading.metrics.fdr_target
    ):
        raise ValueError("evaluator build inputs do not agree")
    context = Path(tempfile.mkdtemp(prefix=".perturbhd-image-", dir=output_root))
    generation: Path | None = None
    binding: PerturbHDEvaluatorBinding | None = None
    try:
        generation = Path(tempfile.mkdtemp(prefix=".perturbhd-image-report-", dir=output_root))
        grader_bundle_digest = _stage_canonical_grader(context)
        report: PerturbHDEvaluatorImageReport | None = None
        bundle: dict[str, object] | None = None
        try:
            labels_payload = _read_unit_payload(
                unit_root,
                "private",
                "labels.parquet",
                expected_digest=build_manifest.labels_digest,
            )
        except FileNotFoundError:
            report = _image_failure(
                contract,
                build_manifest,
                "inconclusive",
                "protected_labels_missing",
                base_image=base_image,
                base_image_license_id=base_image_license_id,
                grader_bundle_digest=grader_bundle_digest,
            )
        except (RuntimeError, ValueError):
            report = _image_failure(
                contract,
                build_manifest,
                "failed",
                "protected_labels_invalid",
                base_image=base_image,
                base_image_license_id=base_image_license_id,
                grader_bundle_digest=grader_bundle_digest,
            )
        else:
            try:
                bundle = _protected_bundle(
                    labels_payload,
                    contract,
                    index,
                    grading_config_digest=grading.digest,
                )
            except RuntimeError:
                report = _image_failure(
                    contract,
                    build_manifest,
                    "inconclusive",
                    "protected_bundle_runtime_unavailable",
                    base_image=base_image,
                    base_image_license_id=base_image_license_id,
                    grader_bundle_digest=grader_bundle_digest,
                )
            except ValueError:
                report = _image_failure(
                    contract,
                    build_manifest,
                    "failed",
                    "protected_labels_invalid",
                    base_image=base_image,
                    base_image_license_id=base_image_license_id,
                    grader_bundle_digest=grader_bundle_digest,
                )
        if report is None:
            assert bundle is not None
            write_json_atomic(context / "evaluator-bundle.json", bundle)
            (context / "evaluate").write_text(
                "#!/usr/local/bin/python\n"
                "from alphadiana.scorer.bio.image_entrypoint import main\n"
                "raise SystemExit(main())\n",
                encoding="utf-8",
            )
            (context / "Containerfile").write_text(
                _containerfile(
                    base_image,
                    contract.unit_id,
                    contract.evaluator_contract_digest,
                    build_manifest.digest,
                    grader_bundle_digest,
                    grading.digest,
                ),
                encoding="utf-8",
            )
            try:
                _verify_base_image(podman, base_image, base_image_license_id)
            except (OSError, subprocess.SubprocessError):
                report = _image_failure(
                    contract,
                    build_manifest,
                    "inconclusive",
                    "runtime_unavailable",
                    base_image=base_image,
                    base_image_license_id=base_image_license_id,
                    grader_bundle_digest=grader_bundle_digest,
                )
            except ValueError:
                report = _image_failure(
                    contract,
                    build_manifest,
                    "failed",
                    "base_image_unverified",
                    base_image=base_image,
                    base_image_license_id=base_image_license_id,
                    grader_bundle_digest=grader_bundle_digest,
                )
        if report is None:
            assert bundle is not None
            try:
                built = subprocess.run(
                    [
                        podman,
                        "build",
                        "--network=none",
                        "--pull=false",
                        "--file",
                        str(context / "Containerfile"),
                        "--tag",
                        image_name,
                        str(context),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                report = _image_failure(
                    contract,
                    build_manifest,
                    "inconclusive",
                    "runtime_unavailable",
                    base_image=base_image,
                    base_image_license_id=base_image_license_id,
                    grader_bundle_digest=grader_bundle_digest,
                )
            else:
                if built.returncode == 125:
                    report = _image_failure(
                        contract,
                        build_manifest,
                        "inconclusive",
                        "runtime_unavailable",
                        base_image=base_image,
                        base_image_license_id=base_image_license_id,
                        grader_bundle_digest=grader_bundle_digest,
                    )
                elif built.returncode != 0:
                    report = _image_failure(
                        contract,
                        build_manifest,
                        "failed",
                        "image_build_failed",
                        base_image=base_image,
                        base_image_license_id=base_image_license_id,
                        grader_bundle_digest=grader_bundle_digest,
                    )
                else:
                    report, binding = _inspect_and_smoke(
                        podman=podman,
                        image_name=image_name,
                        contract=contract,
                        index=index,
                        build_manifest=build_manifest,
                        bundle=bundle,
                        grader_bundle_digest=grader_bundle_digest,
                        base_image=base_image,
                        base_image_license_id=base_image_license_id,
                    )
        _remove_protected_context(context)
        if binding is not None:
            write_json_atomic(generation / "evaluator_binding.json", binding)
        write_json_atomic(generation / "evaluator_image_report.json", report)
        _publish_generation(generation, output_root / "evaluator-image")
        return report
    except BaseException:
        if generation is not None:
            shutil.rmtree(generation, ignore_errors=True)
        raise
    finally:
        try:
            os.lstat(context)
        except FileNotFoundError:
            pass
        else:
            _remove_protected_context(context)


def _protected_bundle(
    labels_payload: bytes,
    contract: PerturbHDTaskContract,
    index: PerturbHDCandidateIndex,
    *,
    grading_config_digest: str,
) -> dict[str, object]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as parquet
    except ImportError as exc:
        raise RuntimeError("evaluator image construction requires pyarrow") from exc
    try:
        labels = parquet.read_table(io.BytesIO(labels_payload))
    except ImportError as exc:
        raise RuntimeError("evaluator image construction requires pyarrow") from exc
    except Exception as exc:
        raise ValueError("protected labels are not a valid Parquet table") from exc
    if not {"pert", "pheno", "hit"}.issubset(labels.column_names):
        raise ValueError("protected labels lack required columns")
    if not pa.types.is_boolean(labels.schema.field("hit").type):
        raise ValueError("protected hits must use a boolean dtype")
    records: dict[tuple[str, str], bool] = {}
    for row in labels.select(["pert", "pheno", "hit"]).to_pylist():
        if (
            not isinstance(row["pert"], str)
            or not isinstance(row["pheno"], str)
            or not isinstance(row["hit"], bool)
        ):
            raise ValueError("protected label rows have invalid value types")
        key = (row["pert"], row["pheno"])
        if key in records:
            raise ValueError("protected labels contain duplicate rows")
        records[key] = row["hit"]
    ordered = []
    for row in index.rows:
        try:
            hit = records.pop((row.pert, row.pheno))
        except KeyError as exc:
            raise ValueError("protected labels do not cover the frozen index") from exc
        ordered.append({"pert": row.pert, "pheno": row.pheno, "hit": hit})
    if records:
        raise ValueError("protected labels contain rows outside the frozen index")
    return {
        "schema_version": 1,
        "unit_id": contract.unit_id,
        "grading_config_digest": grading_config_digest,
        "budget": contract.budget_fraction,
        "fdr": contract.fdr_target,
        "rows": ordered,
    }


def _containerfile(
    base_image: str,
    unit_id: str,
    evaluator_contract_digest: str,
    build_manifest_digest: str,
    grader_bundle_digest: str,
    grading_config_digest: str,
) -> str:
    return (
        f"FROM {base_image}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1\n"
        "ENV PYTHONPATH=/opt/perturb-hd\n"
        f'LABEL org.alphaapollo.perturbhd.unit-id="{unit_id}"\n'
        "LABEL org.alphaapollo.perturbhd.evaluator-contract-digest="
        f'"{evaluator_contract_digest}"\n'
        "LABEL org.alphaapollo.perturbhd.evaluator-build-manifest-digest="
        f'"{build_manifest_digest}"\n'
        "LABEL org.alphaapollo.perturbhd.grader-bundle-digest="
        f'"{grader_bundle_digest}"\n'
        "LABEL org.alphaapollo.perturbhd.grading-config-digest="
        f'"{grading_config_digest}"\n'
        "COPY alphadiana /opt/perturb-hd/alphadiana\n"
        "COPY evaluator-bundle.json /opt/perturb-hd/evaluator-bundle.json\n"
        "COPY --chmod=0500 evaluate /opt/perturb-hd/bin/evaluate\n"
        'ENTRYPOINT ["/opt/perturb-hd/bin/evaluate"]\n'
    )


def _inspect_and_smoke(
    *,
    podman: str,
    image_name: str,
    contract: PerturbHDTaskContract,
    index: PerturbHDCandidateIndex,
    build_manifest: PerturbHDEvaluatorBuildManifest,
    bundle: dict[str, object],
    grader_bundle_digest: str,
    base_image: str,
    base_image_license_id: str,
) -> tuple[PerturbHDEvaluatorImageReport, PerturbHDEvaluatorBinding | None]:
    try:
        inspected = subprocess.run(
            [podman, "image", "inspect", image_name],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return (
            _image_failure(
                contract,
                build_manifest,
                "inconclusive",
                "inspect_unavailable",
                base_image=base_image,
                base_image_license_id=base_image_license_id,
                grader_bundle_digest=grader_bundle_digest,
            ),
            None,
        )
    if inspected.returncode == 125:
        return (
            _image_failure(
                contract,
                build_manifest,
                "inconclusive",
                "inspect_unavailable",
                base_image=base_image,
                base_image_license_id=base_image_license_id,
                grader_bundle_digest=grader_bundle_digest,
            ),
            None,
        )
    try:
        values = json.loads(inspected.stdout)
        value = values[0]
        digest = value["Digest"]
        labels = value["Config"]["Labels"]
    except (IndexError, KeyError, TypeError, json.JSONDecodeError):
        return (
            _image_failure(
                contract,
                build_manifest,
                "failed",
                "invalid_image_inspection",
                base_image=base_image,
                base_image_license_id=base_image_license_id,
                grader_bundle_digest=grader_bundle_digest,
            ),
            None,
        )
    expected_labels = {
        "org.alphaapollo.perturbhd.unit-id": contract.unit_id,
        "org.alphaapollo.perturbhd.evaluator-contract-digest": contract.evaluator_contract_digest,
        "org.alphaapollo.perturbhd.evaluator-build-manifest-digest": build_manifest.digest,
        "org.alphaapollo.perturbhd.grader-bundle-digest": grader_bundle_digest,
        "org.alphaapollo.perturbhd.grading-config-digest": bundle["grading_config_digest"],
    }
    labels_verified = (
        inspected.returncode == 0
        and isinstance(labels, dict)
        and all(labels.get(key) == value for key, value in expected_labels.items())
        and _LABELS.issubset(labels)
    )
    if not isinstance(digest, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is None:
        return (
            _image_failure(
                contract,
                build_manifest,
                "failed",
                "invalid_image_digest",
                base_image=base_image,
                base_image_license_id=base_image_license_id,
                grader_bundle_digest=grader_bundle_digest,
            ),
            None,
        )
    binding = PerturbHDEvaluatorBinding(
        evaluator_contract_digest=contract.evaluator_contract_digest,
        grading_config_digest=str(bundle["grading_config_digest"]),
        image_reference=f"{image_name}@{digest}",
    )
    smoke_passed = False
    if labels_verified:
        phenotype_count = len({row.pheno for row in index.rows})
        rows = tuple(
            RankingRow(
                row.pert,
                row.pheno,
                float(-((row.position // phenotype_count) // 2)),
            )
            for row in index.rows
        )
        submission = RankingSubmission.validate(rows, (row.key for row in index.rows))
        try:
            expected = evaluate_request(
                bundle,
                {"schema_version": 1, "submissions": {"smoke": submission.to_wire()}},
            )
            actual = run_aggregate(
                PodmanEvaluationSandbox(binding.image_reference, executable=podman),
                {"smoke": submission},
            )
            if actual["smoke"].to_wire() != expected["aggregates"]["smoke"]:
                raise ValueError(
                    "protected evaluator smoke result differs from the canonical grader"
                )
            smoke_passed = True
        except EvaluationSandboxUnavailable:
            return (
                _image_failure(
                    contract,
                    build_manifest,
                    "inconclusive",
                    "smoke_runtime_unavailable",
                    base_image=base_image,
                    base_image_license_id=base_image_license_id,
                    grader_bundle_digest=grader_bundle_digest,
                ),
                None,
            )
        except Exception:
            smoke_passed = False
    if not labels_verified or not smoke_passed:
        reason = "image_labels_mismatch" if not labels_verified else "image_smoke_failed"
        return (
            PerturbHDEvaluatorImageReport(
                status="failed",
                unit_id=contract.unit_id,
                evaluator_binding_digest=binding.digest,
                expected_image_digest=digest,
                observed_image_digest=digest,
                evaluator_contract_digest=contract.evaluator_contract_digest,
                evaluator_build_manifest_digest=build_manifest.digest,
                grader_bundle_digest=grader_bundle_digest,
                base_image_reference=base_image,
                base_image_digest=base_image.rsplit("@", 1)[1],
                base_image_license_id=base_image_license_id,
                base_image_verified=True,
                labels_verified=labels_verified,
                smoke_test_passed=smoke_passed,
                reason_code=reason,
            ),
            None,
        )
    return (
        PerturbHDEvaluatorImageReport(
            status="passed",
            unit_id=contract.unit_id,
            evaluator_binding_digest=binding.digest,
            expected_image_digest=digest,
            observed_image_digest=digest,
            evaluator_contract_digest=contract.evaluator_contract_digest,
            evaluator_build_manifest_digest=build_manifest.digest,
            grader_bundle_digest=grader_bundle_digest,
            base_image_reference=base_image,
            base_image_digest=base_image.rsplit("@", 1)[1],
            base_image_license_id=base_image_license_id,
            base_image_verified=True,
            labels_verified=True,
            smoke_test_passed=True,
        ),
        binding,
    )


def _image_failure(
    contract: PerturbHDTaskContract,
    build_manifest: PerturbHDEvaluatorBuildManifest,
    status: str,
    reason_code: str,
    base_image: str,
    base_image_license_id: str,
    grader_bundle_digest: str,
) -> PerturbHDEvaluatorImageReport:
    return PerturbHDEvaluatorImageReport(
        status=status,
        unit_id=contract.unit_id,
        evaluator_contract_digest=contract.evaluator_contract_digest,
        evaluator_build_manifest_digest=build_manifest.digest,
        grader_bundle_digest=grader_bundle_digest,
        base_image_reference=base_image,
        base_image_digest=base_image.rsplit("@", 1)[1],
        base_image_license_id=base_image_license_id,
        base_image_verified=False,
        labels_verified=False,
        smoke_test_passed=False,
        reason_code=reason_code,
    )


def _verify_base_image(podman: str, reference: str, expected_license: str) -> None:
    inspected = subprocess.run(
        [podman, "image", "inspect", reference],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if inspected.returncode != 0:
        raise subprocess.CalledProcessError(inspected.returncode, inspected.args)
    try:
        value = json.loads(inspected.stdout)[0]
        digest = value["Digest"]
        labels = value["Config"]["Labels"] or {}
    except (IndexError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("base image inspection is invalid") from exc
    if digest != reference.rsplit("@", 1)[1]:
        raise ValueError("base image digest does not match its reference")
    if labels.get("org.opencontainers.image.licenses") != expected_license:
        raise ValueError("base image license label does not match its declaration")


def _stage_canonical_grader(context: Path) -> str:
    destination = context / "alphadiana" / "scorer" / "bio"
    destination.mkdir(parents=True)
    for package in (
        context / "alphadiana",
        context / "alphadiana" / "scorer",
    ):
        (package / "__init__.py").write_text("", encoding="utf-8")
    for module in (models, metrics, image_entrypoint):
        source = Path(module.__file__).resolve()
        (destination / source.name).write_bytes(source.read_bytes())
    (destination / "__init__.py").write_text("", encoding="utf-8")
    return _grader_bundle_digest(destination)


def canonical_grader_bundle_digest() -> str:
    return _grader_bundle_digest(
        Path(image_entrypoint.__file__).resolve().parent,
    )


def _grader_bundle_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    for module in (models, metrics, image_entrypoint):
        source = directory / Path(module.__file__).name
        digest.update(source.name.encode())
        digest.update(b"\0")
        digest.update(source.read_bytes())
    return f"sha256:{digest.hexdigest()}"


def canonical_metrics_digest() -> str:
    digest = hashlib.sha256()
    for module in (models, metrics):
        source = Path(module.__file__).resolve()
        digest.update(source.name.encode())
        digest.update(b"\0")
        digest.update(source.read_bytes())
    return f"sha256:{digest.hexdigest()}"


def _publish_generation(staging: Path, destination: Path) -> None:
    try:
        metadata = os.lstat(destination)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("evaluator-image destination must be a real directory")
    commit_directory(staging, destination, replace=True)


def _remove_protected_context(context: Path) -> None:
    shutil.rmtree(context)
    try:
        os.lstat(context)
    except FileNotFoundError:
        return
    raise RuntimeError("protected evaluator image context could not be removed")


def _read_unit_contract(unit_root: Path, directory: str, filename: str, model):
    payload = _read_unit_payload(unit_root, directory, filename)
    try:
        json.loads(payload, object_pairs_hook=_reject_duplicate_pairs)
        return model.model_validate_json(payload)
    except ValueError as exc:
        raise ValueError(f"evaluator {directory} contract is invalid: {filename}") from exc


def _read_unit_payload(
    unit_root: Path,
    directory: str,
    filename: str,
    *,
    expected_digest: str | None = None,
) -> bytes:
    root_descriptor = _open_directory_tree(unit_root)
    directory_descriptor = -1
    descriptor = -1
    try:
        try:
            directory_descriptor = os.open(
                directory,
                os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
                dir_fd=root_descriptor,
            )
        except OSError:
            raise FileNotFoundError("evaluator unit directory is missing or unsafe") from None
        try:
            metadata = os.stat(filename, dir_fd=directory_descriptor, follow_symlinks=False)
        except FileNotFoundError:
            raise FileNotFoundError("evaluator unit input is missing") from None
        except OSError:
            raise RuntimeError("evaluator unit input cannot be inspected safely") from None
        if not stat.S_ISREG(metadata.st_mode):
            raise RuntimeError("evaluator unit input is not a regular file")
        try:
            descriptor = os.open(
                filename,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
                dir_fd=directory_descriptor,
            )
        except FileNotFoundError:
            raise FileNotFoundError("evaluator unit input is missing") from None
        except OSError:
            raise RuntimeError("evaluator unit input cannot be opened safely") from None
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise RuntimeError("evaluator unit input is not a regular file")
        if opened.st_size > _MAX_UNIT_INPUT_BYTES:
            raise ValueError("evaluator unit input exceeds its size limit")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            payload = handle.read(_MAX_UNIT_INPUT_BYTES + 1)
        after = os.fstat(descriptor)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
        ):
            raise RuntimeError("evaluator unit input changed while reading")
        if len(payload) > _MAX_UNIT_INPUT_BYTES:
            raise ValueError("evaluator unit input exceeds its size limit")
    except FileNotFoundError:
        raise
    except OSError:
        raise RuntimeError("evaluator unit input cannot be read safely") from None
    finally:
        for opened_descriptor in (descriptor, directory_descriptor, root_descriptor):
            if opened_descriptor >= 0:
                os.close(opened_descriptor)
    if expected_digest is not None:
        digest = f"sha256:{hashlib.sha256(payload).hexdigest()}"
        if digest != expected_digest:
            raise ValueError("protected evaluator input does not match its build manifest")
    return payload


def _open_directory_tree(path: Path) -> int:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("evaluator unit root must be absolute")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
    except OSError:
        os.close(descriptor)
        raise FileNotFoundError("evaluator unit directory is missing or unsafe") from None
    return descriptor


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


__all__ = [
    "build_evaluator_image",
    "canonical_grader_bundle_digest",
    "canonical_metrics_digest",
]
