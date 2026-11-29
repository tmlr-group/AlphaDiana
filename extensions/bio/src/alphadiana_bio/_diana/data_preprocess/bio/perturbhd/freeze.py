"""Final PerturbHD readiness decision and Ready-only handoff publication."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from pathlib import Path

from alphadiana.scorer.bio import load_packaged_bio_grading_config
from alphadiana.data_preprocess.io import commit_directory

from .conformance import UPSTREAM_REVISION
from .contracts import (
    DATASET_IDS,
    DISPLAY_METHODS,
    FREEZE_SOURCE_IDS,
    OFFICIAL_EVALUATED_STREAMS,
    PerturbHDCandidateIndex,
    PerturbHDConformanceReport,
    PerturbHDEvaluatorBinding,
    PerturbHDEvaluatorBuildManifest,
    PerturbHDEvaluatorImageReport,
    PerturbHDFreezeDecision,
    PerturbHDFreezeManifest,
    PerturbHDFreezeUnit,
    PerturbHDPinnedFile,
    PerturbHDReconstructionReport,
    PerturbHDScaleReport,
    PerturbHDSourceVerificationReport,
    PerturbHDSplitBuildReport,
    PerturbHDSplitGenerationReceipt,
    PerturbHDSplitManifest,
    PerturbHDTaskBinding,
    PerturbHDTaskContract,
    _read_pinned_bytes,
    file_digest,
    load_contract,
    resolve_ready_task_handoff,
    resolve_task_handoff,
    unit_id,
)
from .evaluator_image import canonical_grader_bundle_digest, canonical_metrics_digest
from .reconstruction import (
    PERTURBHD_EVALUATOR_CONTRACT_DIGEST,
    REPRESENTATIVE_UNIT,
    SOURCE_BY_DATASET,
)
from .source_and_splits import (
    gate_b_verification_failure,
    load_source_registry,
    representative_verification_failure,
    split_generation_verification_failure,
    validate_owned_split_reference,
    write_json_atomic,
)


def freeze_perturbhd(
    *,
    conformance_report: Path,
    split_build: Path,
    reconstruction_report: Path,
    scale_report: Path,
    units_root: Path,
    output_root: Path,
    next_owner: str = "@ZYM66",
) -> PerturbHDFreezeDecision:
    """Publish one decision and a freeze manifest only for complete Ready evidence."""

    registry = load_source_registry()
    failures: set[str] = set()
    missing: set[str] = set()
    gate_a = _load_evidence(
        conformance_report,
        PerturbHDConformanceReport,
        "gate_a",
        failures,
        missing,
    )
    split_report = _load_evidence(
        Path(split_build) / "reports" / "split-build.json",
        PerturbHDSplitBuildReport,
        "split_build",
        failures,
        missing,
    )
    split_receipt = None
    if split_report is not None and split_report.status == "passed":
        split_receipt = _load_evidence(
            Path(split_build) / "reports" / "split-generation-receipt.json",
            PerturbHDSplitGenerationReceipt,
            "split_generation_receipt",
            failures,
            missing,
        )
    gate_b = _load_evidence(
        reconstruction_report,
        PerturbHDReconstructionReport,
        "gate_b",
        failures,
        missing,
    )
    scale = _load_evidence(
        scale_report,
        PerturbHDScaleReport,
        "scale",
        failures,
        missing,
    )
    if gate_a is not None:
        _classify_status(gate_a.status, "gate_a", failures, missing)
        if gate_a.metric_implementation_digest != canonical_metrics_digest():
            failures.add("gate_a_metric_implementation_stale")
    if split_report is not None:
        _classify_status(split_report.status, "split_build", failures, missing)
        if split_report.source_registry_digest != registry.digest:
            failures.add("split_registry_mismatch")
    if gate_b is not None:
        _classify_status(gate_b.status, "gate_b", failures, missing)
        if gate_b.source_registry_digest != registry.digest:
            failures.add("gate_b_registry_mismatch")
        if gate_a is not None and gate_b.conformance_report_digest != gate_a.digest:
            failures.add("gate_b_conformance_lineage_mismatch")
        if split_report is not None and gate_b.split_build_report_digest != split_report.digest:
            failures.add("gate_b_split_lineage_mismatch")
    if scale is not None:
        _classify_status(scale.status, "scale", failures, missing)
        if scale.source_registry_digest != registry.digest:
            failures.add("scale_registry_mismatch")
        if gate_a is not None and scale.conformance_report_digest != gate_a.digest:
            failures.add("scale_conformance_lineage_mismatch")
        if split_report is not None and scale.split_build_report_digest != split_report.digest:
            failures.add("scale_split_lineage_mismatch")
        scale_source = _load_evidence(
            Path(scale_report).parent / "source-verification.json",
            PerturbHDSourceVerificationReport,
            "scale_source_verification",
            failures,
            missing,
        )
        if scale_source is not None and (
            scale.source_verification_report_digest != scale_source.digest
            or (scale.status == "passed" and scale_source.status != "passed")
            or scale_source.source_registry_digest != registry.digest
            or (
                scale.status == "passed"
                and gate_b_verification_failure(registry, scale_source) is not None
            )
        ):
            failures.add("scale_source_lineage_mismatch")
    split_source = None
    if split_report is not None:
        split_source = _load_evidence(
            Path(split_build) / "reports" / "source-verification.json",
            PerturbHDSourceVerificationReport,
            "split_source_verification",
            failures,
            missing,
        )
        if split_source is not None and (
            split_report.source_verification_report_digest != split_source.digest
            or (split_report.status == "passed" and split_source.status != "passed")
            or split_source.source_registry_digest != registry.digest
            or (
                split_report.status == "passed"
                and split_generation_verification_failure(registry, split_source) is not None
            )
        ):
            failures.add("split_source_lineage_mismatch")
        if (
            split_report.status == "passed"
            and split_receipt is not None
            and (
                split_report.split_generation_receipt_digest != split_receipt.digest
                or split_report.reference_split_build_digest
                != split_receipt.reference_split_build_digest
                or split_source is None
                or split_receipt.source_verification_report_digest != split_source.digest
            )
        ):
            failures.add("split_receipt_lineage_mismatch")
        if split_report.status == "passed" and split_receipt is not None:
            try:
                validate_owned_split_reference(split_build, split_report, split_receipt)
            except FileNotFoundError:
                missing.add("split_reference_missing")
            except (RuntimeError, TypeError, ValueError):
                failures.add("split_reference_invalid")
    if gate_b is not None:
        gate_b_source = _load_evidence(
            Path(reconstruction_report).parent / "source-verification.json",
            PerturbHDSourceVerificationReport,
            "gate_b_source_verification",
            failures,
            missing,
        )
        if gate_b_source is not None and (
            gate_b.source_verification_report_digest != gate_b_source.digest
            or (gate_b.status == "passed" and gate_b_source.status != "passed")
            or gate_b_source.source_registry_digest != registry.digest
            or (
                gate_b.status == "passed"
                and representative_verification_failure(registry, gate_b_source) is not None
            )
        ):
            failures.add("gate_b_source_lineage_mismatch")
    freeze_sources = tuple(
        source
        for source_id in FREEZE_SOURCE_IDS
        for source in registry.entries
        if source.source_id == source_id
    )
    if any(source.identity_status != "verified" for source in freeze_sources):
        missing.add("source_identity_unreviewed")
    if any(source.license_status == "incompatible" for source in freeze_sources):
        failures.add("source_license_incompatible")
    if any(source.license_status == "unknown" for source in freeze_sources):
        missing.add("source_license_unreviewed")

    units: list[PerturbHDFreezeUnit] = []
    if not failures and not missing:
        assert scale is not None
        assert split_report is not None and split_receipt is not None and split_source is not None
        scale_units = {item.unit_id: item for item in scale.units}
        for dataset_id in DATASET_IDS:
            for seed in (1, 2, 3):
                identity = unit_id(dataset_id, seed)
                try:
                    accepted = _load_freeze_unit(
                        Path(units_root) / identity,
                        expected_unit_id=identity,
                        source_registry_digest=registry.digest,
                        split_report=split_report,
                        split_receipt=split_receipt,
                        split_source=split_source,
                    )
                    scaled = scale_units.get(identity)
                    if (
                        scaled is None
                        or scaled.task_contract_digest != accepted.task_contract_digest
                        or scaled.candidate_index_digest != accepted.candidate_index_digest
                        or scaled.evaluator_build_manifest_digest
                        != accepted.evaluator_build_manifest_digest
                    ):
                        raise ValueError("scale report unit does not match freeze artifacts")
                    unit_report = load_contract(
                        Path(units_root) / identity / "private" / "reconstruction_report.json",
                        PerturbHDReconstructionReport,
                    )
                    if (
                        unit_report.status != "passed"
                        or scaled.reconstruction_report_digest != unit_report.digest
                        or unit_report.unit_id != identity
                        or unit_report.source_registry_digest != registry.digest
                        or unit_report.source_verification_report_digest
                        != scale.source_verification_report_digest
                        or unit_report.conformance_report_digest != scale.conformance_report_digest
                        or unit_report.split_build_report_digest != scale.split_build_report_digest
                        or unit_report.comparison is None
                        or unit_report.comparison.formal_candidate_rows
                        != accepted.candidate_index_rows
                        or unit_report.task_contract_digest != accepted.task_contract_digest
                        or unit_report.candidate_index_digest != accepted.candidate_index_digest
                        or unit_report.evaluator_build_manifest_digest
                        != accepted.evaluator_build_manifest_digest
                    ):
                        raise ValueError("scale unit reconstruction lineage mismatch")
                    units.append(accepted)
                except FileNotFoundError:
                    missing.add("unit_artifacts_missing")
                except (RuntimeError, TypeError, ValueError):
                    failures.add("unit_artifacts_invalid")

    if units and any(unit.phenotype_ids != units[0].phenotype_ids for unit in units):
        failures.add("unit_phenotype_identity_mismatch")

    if not failures and not missing and len(units) == 12 and gate_b is not None:
        representative = next(
            unit for unit in units if unit.unit_id == "nadig_hepg2_essential_full-seed1"
        )
        if (
            gate_b.unit_id != REPRESENTATIVE_UNIT
            or gate_b.comparison is None
            or gate_b.comparison.formal_candidate_rows != representative.candidate_index_rows
            or gate_b.task_contract_digest != representative.task_contract_digest
            or gate_b.candidate_index_digest != representative.candidate_index_digest
            or gate_b.evaluator_build_manifest_digest
            != representative.evaluator_build_manifest_digest
        ):
            failures.add("gate_b_unit_lineage_mismatch")

    manifest: PerturbHDFreezeManifest | None = None
    if not failures and not missing and len(units) == 12:
        assert gate_a is not None and split_report is not None and gate_b is not None
        assert scale is not None
        manifest = PerturbHDFreezeManifest(
            upstream_revision=UPSTREAM_REVISION,
            source_registry_digest=registry.digest,
            sources=registry.entries,
            conformance_report_digest=gate_a.digest,
            split_build_report_digest=split_report.digest,
            reconstruction_report_digest=gate_b.digest,
            scale_report_digest=scale.digest,
            evaluator_contract_digest=PERTURBHD_EVALUATOR_CONTRACT_DIGEST,
            phenotype_collection="MSigDB-2023.1.Hs-h.all",
            phenotype_ids=units[0].phenotype_ids,
            display_methods=DISPLAY_METHODS,
            official_evaluated_streams=OFFICIAL_EVALUATED_STREAMS,
            units=tuple(units),
        )
        decision = PerturbHDFreezeDecision(
            status="Ready",
            source_registry_digest=registry.digest,
            conformance_report_digest=gate_a.digest,
            split_build_report_digest=split_report.digest,
            reconstruction_report_digest=gate_b.digest,
            scale_report_digest=scale.digest,
            accepted_unit_count=12,
            freeze_manifest_digest=manifest.digest,
        )
    else:
        status = "Not ready" if failures else "Inconclusive"
        reasons = tuple(sorted(failures or missing or {"twelve_units_incomplete"}))
        decision = PerturbHDFreezeDecision(
            status=status,
            source_registry_digest=registry.digest,
            conformance_report_digest=gate_a.digest if gate_a else None,
            split_build_report_digest=split_report.digest if split_report else None,
            reconstruction_report_digest=gate_b.digest if gate_b else None,
            scale_report_digest=scale.digest if scale else None,
            accepted_unit_count=len(units),
            reason_codes=reasons,
            next_owner=next_owner,
        )

    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".perturbhd-freeze-", dir=output_root))
    try:
        write_json_atomic(staging / "reports" / "freeze-decision.json", decision)
        if manifest is not None:
            write_json_atomic(staging / "reports" / "freeze-manifest.json", manifest)
            _stage_ready_handoff(
                staging,
                Path(units_root),
                manifest,
            )
        _publish_generation(staging, output_root / "freeze")
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return decision


def load_ready_freeze(
    decision_path: Path,
    manifest_path: Path,
) -> PerturbHDFreezeManifest:
    """Load the public #339 handoff and refuse every non-Ready disposition."""

    decision = load_contract(decision_path, PerturbHDFreezeDecision)
    if decision.status != "Ready" or decision.freeze_manifest_digest is None:
        raise ValueError("PerturbHD freeze decision is not Ready")
    manifest = load_contract(manifest_path, PerturbHDFreezeManifest)
    if manifest.digest != decision.freeze_manifest_digest or len(manifest.units) != 12:
        raise ValueError("PerturbHD freeze manifest does not match the Ready decision")
    if (
        decision.source_registry_digest != manifest.source_registry_digest
        or decision.conformance_report_digest != manifest.conformance_report_digest
        or decision.split_build_report_digest != manifest.split_build_report_digest
        or decision.reconstruction_report_digest != manifest.reconstruction_report_digest
        or decision.scale_report_digest != manifest.scale_report_digest
    ):
        raise ValueError("PerturbHD Ready decision and manifest evidence disagree")
    return manifest


def _load_freeze_unit(
    root: Path,
    *,
    expected_unit_id: str,
    source_registry_digest: str,
    split_report: PerturbHDSplitBuildReport,
    split_receipt: PerturbHDSplitGenerationReceipt,
    split_source: PerturbHDSourceVerificationReport,
) -> PerturbHDFreezeUnit:
    contract = load_contract(root / "public" / "task_contract.json", PerturbHDTaskContract)
    index = load_contract(root / "public" / "candidate_index.json", PerturbHDCandidateIndex)
    split = load_contract(root / "public" / "split_manifest.json", PerturbHDSplitManifest)
    task_binding = PerturbHDTaskBinding(
        unit_id=expected_unit_id,
        task_contract=_pin_file(root / "public" / "task_contract.json", root=root),
        candidate_index=_pin_file(root / "public" / "candidate_index.json", root=root),
        split_manifest=_pin_file(root / "public" / "split_manifest.json", root=root),
        public_tasks=_pin_file(root / "public" / "public_tasks.jsonl", root=root),
    )
    resolve_task_handoff(task_binding, root=root)
    build = load_contract(
        root / "private" / "evaluator_build_manifest.json",
        PerturbHDEvaluatorBuildManifest,
    )
    image_report = load_contract(
        root / "private" / "evaluator-image" / "evaluator_image_report.json",
        PerturbHDEvaluatorImageReport,
    )
    if image_report.status == "inconclusive":
        raise FileNotFoundError("evaluator image evidence is inconclusive")
    if image_report.status == "failed":
        raise ValueError("evaluator image evidence failed")
    binding = load_contract(
        root / "private" / "evaluator-image" / "evaluator_binding.json",
        PerturbHDEvaluatorBinding,
    )
    if (
        contract.unit_id != expected_unit_id
        or index.unit_id != expected_unit_id
        or split.unit_id != expected_unit_id
        or build.unit_id != expected_unit_id
        or image_report.unit_id != expected_unit_id
    ):
        raise ValueError("freeze unit identity mismatch")
    contract.to_task_package(index)
    phenotypes = tuple(sorted({row.pheno for row in index.rows}))
    expected_index = tuple(
        (perturbation, phenotype)
        for perturbation in split.test_perturbations
        for phenotype in phenotypes
    )
    actual_index = tuple((row.pert, row.pheno) for row in index.rows)
    split_evidence = {item.unit_id: item for item in split_report.manifests}.get(expected_unit_id)
    receipt_unit = {item.unit_id: item for item in split_receipt.units}.get(expected_unit_id)
    source_entry = {item.source_id: item for item in split_source.entries}.get(
        SOURCE_BY_DATASET[contract.dataset_id]
    )
    if (
        contract.source_registry_digest != source_registry_digest
        or contract.split_manifest_digest != split.digest
        or split.test_perturbations != contract.test_perturbation_ids
        or len(phenotypes) != 50
        or actual_index != expected_index
        or split_evidence is None
        or split_evidence.manifest_digest != split.digest
        or receipt_unit is None
        or receipt_unit.output_manifest_digest != split.digest
        or source_entry is None
        or source_entry.observed_sha256 is None
        or receipt_unit.input_dataset_digest != source_entry.observed_sha256
        or split.generator_revision != split_receipt.generator_revision
        or split.environment_digest != split_receipt.environment_digest
        or build.task_contract_digest != contract.digest
        or build.candidate_index_digest != index.digest
        or build.split_manifest_digest != split.digest
        or build.row_count != len(index.rows)
        or build.source_registry_digest != source_registry_digest
        or build.evaluator_contract_digest != PERTURBHD_EVALUATOR_CONTRACT_DIGEST
        or binding.evaluator_contract_digest != PERTURBHD_EVALUATOR_CONTRACT_DIGEST
        or binding.grading_config_digest != load_packaged_bio_grading_config().digest
        or image_report.status != "passed"
        or image_report.evaluator_binding_digest != binding.digest
        or image_report.evaluator_build_manifest_digest != build.digest
        or image_report.evaluator_contract_digest != PERTURBHD_EVALUATOR_CONTRACT_DIGEST
        or image_report.grader_bundle_digest != canonical_grader_bundle_digest()
    ):
        raise ValueError("freeze unit evidence mismatch")
    image_digest = binding.image_reference.rsplit("@", 1)[1]
    if (
        image_report.expected_image_digest != image_digest
        or image_report.observed_image_digest != image_digest
    ):
        raise ValueError("freeze evaluator image digest evidence mismatch")
    if (
        file_digest(root / "private" / "effects.parquet") != build.effects_digest
        or file_digest(root / "private" / "labels.parquet") != build.labels_digest
    ):
        raise ValueError("freeze protected artifacts do not match their manifest")
    return PerturbHDFreezeUnit(
        unit_id=expected_unit_id,
        phenotype_ids=phenotypes,
        candidate_index_rows=len(index.rows),
        task_contract_digest=contract.digest,
        candidate_index_digest=index.digest,
        split_manifest_digest=split.digest,
        public_tasks_digest=task_binding.public_tasks.sha256,
        evaluator_build_manifest_digest=build.digest,
        evaluator_binding_digest=binding.digest,
        evaluator_image_report_digest=image_report.digest,
    )


def _pin_file(path: Path, *, root: Path) -> PerturbHDPinnedFile:
    path = Path(os.path.abspath(Path(path).expanduser()))
    root = Path(os.path.abspath(Path(root).expanduser()))
    try:
        relative_path = path.relative_to(root)
    except ValueError as exc:
        raise ValueError("freeze handoff file is outside its unit root") from exc
    try:
        metadata = os.lstat(path)
    except OSError as exc:
        raise FileNotFoundError("freeze handoff file is missing") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise FileNotFoundError("freeze handoff file is missing or unsafe")
    return PerturbHDPinnedFile(
        path=relative_path,
        size_bytes=metadata.st_size,
        sha256=file_digest(path),
    )


def _stage_ready_handoff(
    staging: Path,
    units_root: Path,
    manifest: PerturbHDFreezeManifest,
) -> None:
    for frozen in manifest.units:
        source_unit_root = units_root / frozen.unit_id
        source_root = source_unit_root / "public"
        source_binding = PerturbHDTaskBinding(
            unit_id=frozen.unit_id,
            task_contract=_pin_file(source_root / "task_contract.json", root=source_unit_root),
            candidate_index=_pin_file(source_root / "candidate_index.json", root=source_unit_root),
            split_manifest=_pin_file(source_root / "split_manifest.json", root=source_unit_root),
            public_tasks=_pin_file(source_root / "public_tasks.jsonl", root=source_unit_root),
        )
        resolve_ready_task_handoff(manifest, source_binding, root=source_unit_root)
        staged_unit_root = staging / "units" / frozen.unit_id
        staged_public = staged_unit_root / "public"
        for filename, model in (
            ("task_contract.json", PerturbHDTaskContract),
            ("candidate_index.json", PerturbHDCandidateIndex),
            ("split_manifest.json", PerturbHDSplitManifest),
        ):
            write_json_atomic(
                staged_public / filename,
                load_contract(source_root / filename, model),
            )
        staged_public.mkdir(parents=True, exist_ok=True)
        (staged_public / "public_tasks.jsonl").write_bytes(
            _read_pinned_bytes(source_binding.public_tasks, root=source_unit_root)
        )
        staged_binding = PerturbHDTaskBinding(
            unit_id=frozen.unit_id,
            task_contract=_pin_file(staged_public / "task_contract.json", root=staged_unit_root),
            candidate_index=_pin_file(
                staged_public / "candidate_index.json", root=staged_unit_root
            ),
            split_manifest=_pin_file(staged_public / "split_manifest.json", root=staged_unit_root),
            public_tasks=_pin_file(staged_public / "public_tasks.jsonl", root=staged_unit_root),
        )
        resolve_ready_task_handoff(manifest, staged_binding, root=staged_unit_root)
        write_json_atomic(staged_unit_root / "task_binding.json", staged_binding)


def _load_evidence(path: Path, model, name: str, failures: set[str], missing: set[str]):
    try:
        return load_contract(path, model)
    except FileNotFoundError:
        missing.add(f"{name}_missing")
    except (RuntimeError, TypeError, ValueError):
        failures.add(f"{name}_invalid")
    return None


def _classify_status(
    status: str,
    name: str,
    failures: set[str],
    missing: set[str],
) -> None:
    if status == "failed":
        failures.add(f"{name}_failed")
    elif status == "inconclusive":
        missing.add(f"{name}_inconclusive")


def _publish_generation(staging: Path, destination: Path) -> None:
    try:
        metadata = os.lstat(destination)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("freeze destination must be a real directory")
    commit_directory(staging, destination, replace=True)


__all__ = ["freeze_perturbhd", "load_ready_freeze"]
