"""Representative raw-source reconstruction for the PerturbHD Gate B."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import resource
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Any

from alphadiana.data_preprocess.bio.task_package import TaskPackage
from alphadiana.data_preprocess.io import commit_directory

from .conformance import (
    ANALYSIS_ARCHIVE_DIGEST,
    UPSTREAM_REVISION,
    load_official_unit,
    verified_analysis_directory,
)
from .contracts import (
    CELL_LINES,
    DATASET_IDS,
    GATE_B_SOURCE_IDS,
    PROTECTED_FIELDS,
    PUBLIC_FIELDS,
    REPRESENTATIVE_SOURCE_IDS,
    CandidateIndexRow,
    PerturbHDCandidateIndex,
    PerturbHDConformanceReport,
    PerturbHDEvaluatorBuildManifest,
    PerturbHDReconstructionComparison,
    PerturbHDReconstructionEnvironment,
    PerturbHDReconstructionReport,
    PerturbHDResourceUsage,
    PerturbHDScaleReport,
    PerturbHDScaleUnit,
    PerturbHDSourceVerificationReport,
    PerturbHDSplitBuildReport,
    PerturbHDSplitGenerationReceipt,
    PerturbHDSplitManifest,
    PerturbHDTaskContract,
    SourceVerificationEntry,
    canonical_digest,
    file_digest,
    load_conformance_report,
    load_contract,
)
from .source_and_splits import (
    load_source_registry,
    source_path,
    split_generation_verification_failure,
    validate_owned_split_reference,
    verify_sources,
    write_json_atomic,
)

REPRESENTATIVE_UNIT = "nadig_hepg2_essential_full-seed1"
REPRESENTATIVE_DATASET = "nadig_hepg2_essential_full"
SOURCE_BY_DATASET = {
    "replogle_k562_essential_full": "replogle-k562-essential",
    "replogle_rpe1_essential_full": "replogle-rpe1-essential",
    "nadig_hepg2_essential_full": "nadig-hepg2",
    "nadig_jurkat_essential_full": "nadig-jurkat",
}
EFFECT_TOLERANCE = 1e-8
PERTURBHD_EVALUATOR_CONTRACT_DIGEST = canonical_digest(
    {
        "schema_version": 1,
        "metrics": ("recall_at_budget", "recall_at_fdr"),
        "budget_fraction": 0.05,
        "fdr_target": 0.20,
        "fdr_tie_permutations": 100,
        "rng_seed": 0,
        "phenotype_order": "lexical",
        "hit_fraction": 0.02,
        "hit_count": "max(1,floor(fraction*n))",
        "hit_boundary": "nlargest(n).min; greater-than-or-equal preserves ties",
    }
)


class InsufficientReconstructionEvidence(RuntimeError):
    """A raw/official comparison cannot be classified safely."""


def run_representative_reconstruction(
    *,
    cache_root: Path,
    split_build: Path,
    conformance_report: Path,
    archive: Path,
    output_root: Path,
) -> PerturbHDReconstructionReport:
    """Run Gate B or publish one explicit failed/inconclusive report."""

    started = time.monotonic()
    registry = load_source_registry()
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".perturbhd-reconstruction-", dir=output_root))
    try:
        source_report = verify_sources(cache_root, scope="representative")
    except Exception:
        source_report = PerturbHDSourceVerificationReport(
            scope="representative",
            status="failed",
            source_registry_digest=registry.digest,
            entries=tuple(
                SourceVerificationEntry(
                    source_id=source_id,
                    status="mismatch",
                    reason_code="source_verification_error",
                )
                for source_id in REPRESENTATIVE_SOURCE_IDS
            ),
        )
    write_json_atomic(staging / "reports" / "source-verification.json", source_report)
    split_report: PerturbHDSplitBuildReport | None = None
    gate_a: PerturbHDConformanceReport | None = None
    missing: list[str] = []
    errors: list[str] = []
    classification = "insufficient-evidence"
    try:
        if source_report.status == "failed":
            errors.append("Gate B source verification failed")
            classification = "reconstruction-error"
        elif source_report.status == "inconclusive":
            missing.append(
                "reviewed identities, licenses, and local bytes for representative Gate B sources"
            )

        try:
            split_report = load_contract(
                Path(split_build) / "reports" / "split-build.json",
                PerturbHDSplitBuildReport,
            )
        except FileNotFoundError:
            missing.append("split build report")
        except (RuntimeError, TypeError, ValueError) as exc:
            errors.append(f"split build is invalid: {type(exc).__name__}")
            classification = "reconstruction-error"
        else:
            if split_report.status == "failed":
                errors.append("official split build failed")
                classification = "reconstruction-error"
            elif split_report.status == "inconclusive":
                missing.extend(split_report.missing_evidence or ("official split evidence",))

        try:
            gate_a = load_conformance_report(conformance_report)
        except FileNotFoundError:
            missing.append("Gate A conformance report")
        except (RuntimeError, TypeError, ValueError) as exc:
            errors.append(f"Gate A report is invalid: {type(exc).__name__}")
            classification = "reconstruction-error"
        else:
            if gate_a.status != "passed":
                errors.append("Gate A conformance did not pass")
                classification = "reconstruction-error"
            if gate_a.analysis_archive_digest != ANALYSIS_ARCHIVE_DIGEST:
                errors.append("Gate A report does not identify the pinned analysis archive")
                classification = "reconstruction-error"

        if errors or missing:
            status = "failed" if errors else "inconclusive"
            report = PerturbHDReconstructionReport(
                status=status,
                classification=classification,
                unit_id=REPRESENTATIVE_UNIT,
                source_registry_digest=registry.digest,
                source_verification_report_digest=source_report.digest,
                split_build_report_digest=split_report.digest if split_report else None,
                conformance_report_digest=gate_a.digest if gate_a else None,
                resources=_resource_usage(started, staging),
                missing_evidence=tuple(sorted(set(missing))),
                errors=tuple(sorted(set(errors))),
            )
        else:
            assert split_report is not None and gate_a is not None
            try:
                report = _run_raw_gate(
                    unit_identity=REPRESENTATIVE_UNIT,
                    dataset_id=REPRESENTATIVE_DATASET,
                    seed=1,
                    cache_root=cache_root,
                    split_build=Path(split_build),
                    archive=archive,
                    staging=staging,
                    source_report=source_report,
                    split_report=split_report,
                    gate_a=gate_a,
                    started=started,
                )
            except InsufficientReconstructionEvidence:
                report = PerturbHDReconstructionReport(
                    status="inconclusive",
                    classification="insufficient-evidence",
                    unit_id=REPRESENTATIVE_UNIT,
                    source_registry_digest=registry.digest,
                    source_verification_report_digest=source_report.digest,
                    split_build_report_digest=split_report.digest,
                    conformance_report_digest=gate_a.digest,
                    resources=_resource_usage(started, staging),
                    missing_evidence=("finite aligned raw and official pathway effects",),
                )
            except Exception as exc:
                report = PerturbHDReconstructionReport(
                    status="failed",
                    classification="reconstruction-error",
                    unit_id=REPRESENTATIVE_UNIT,
                    source_registry_digest=registry.digest,
                    source_verification_report_digest=source_report.digest,
                    split_build_report_digest=split_report.digest,
                    conformance_report_digest=gate_a.digest,
                    resources=_resource_usage(started, staging),
                    errors=(f"raw reconstruction failed: {type(exc).__name__}",),
                )
        if report.status != "passed":
            units = staging / "units"
            try:
                units_metadata = os.lstat(units)
            except FileNotFoundError:
                units_metadata = None
            if units_metadata is not None:
                if stat.S_ISLNK(units_metadata.st_mode) or not stat.S_ISDIR(units_metadata.st_mode):
                    raise RuntimeError("protected reconstruction artifacts have unsafe type")
                shutil.rmtree(units)
            try:
                os.lstat(units)
            except FileNotFoundError:
                pass
            else:
                raise RuntimeError("protected reconstruction artifacts could not be removed")
            report = report.model_copy(update={"resources": _resource_usage(started, staging)})
        write_json_atomic(staging / "reports" / "reconstruction-gate-b.json", report)
        _publish_generation(staging, output_root / "reconstruction")
        return report
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def run_all_unit_reconstruction(
    *,
    cache_root: Path,
    split_build: Path,
    conformance_report: Path,
    archive: Path,
    output_root: Path,
) -> PerturbHDScaleReport:
    """Build all twelve unit bundles, or atomically publish report-only evidence."""

    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".perturbhd-scale-", dir=output_root))
    try:
        return _run_all_unit_reconstruction(
            cache_root=cache_root,
            split_build=split_build,
            conformance_report=conformance_report,
            archive=archive,
            output_root=output_root,
            staging=staging,
        )
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _run_all_unit_reconstruction(
    *,
    cache_root: Path,
    split_build: Path,
    conformance_report: Path,
    archive: Path,
    output_root: Path,
    staging: Path,
) -> PerturbHDScaleReport:
    registry = load_source_registry()
    try:
        source_report = verify_sources(cache_root, scope="gate-b")
    except Exception:
        source_report = PerturbHDSourceVerificationReport(
            scope="gate-b",
            status="failed",
            source_registry_digest=registry.digest,
            entries=tuple(
                SourceVerificationEntry(
                    source_id=source_id,
                    status="mismatch",
                    reason_code="source_verification_error",
                )
                for source_id in GATE_B_SOURCE_IDS
            ),
        )
    write_json_atomic(staging / "reports" / "source-verification.json", source_report)
    errors: list[str] = []
    missing: list[str] = []
    split_report: PerturbHDSplitBuildReport | None = None
    gate_a: PerturbHDConformanceReport | None = None
    if source_report.status == "failed":
        errors.append("Gate B source verification failed")
    elif source_report.status == "inconclusive":
        missing.append("reviewed full Gate B source identities, licenses, and bytes")
    try:
        split_report = load_contract(
            Path(split_build) / "reports" / "split-build.json",
            PerturbHDSplitBuildReport,
        )
    except FileNotFoundError:
        missing.append("split build report")
    except (RuntimeError, TypeError, ValueError):
        errors.append("split build is invalid")
    else:
        if split_report.status == "failed":
            errors.append("official split build failed")
        elif split_report.status == "inconclusive":
            missing.extend(split_report.missing_evidence or ("official split evidence",))
    try:
        gate_a = load_conformance_report(conformance_report)
    except FileNotFoundError:
        missing.append("Gate A conformance report")
    except (RuntimeError, TypeError, ValueError):
        errors.append("Gate A report is invalid")
    else:
        if gate_a.status != "passed" or gate_a.analysis_archive_digest != ANALYSIS_ARCHIVE_DIGEST:
            errors.append("Gate A conformance did not pass against the pinned archive")

    unit_evidence: list[PerturbHDScaleUnit] = []
    if not errors and not missing:
        assert split_report is not None and gate_a is not None
        observed_cache: dict[str, tuple[Any, PerturbHDReconstructionEnvironment]] = {}
        for dataset_id in DATASET_IDS:
            for seed in (1, 2, 3):
                identity = f"{dataset_id}-seed{seed}"
                try:
                    report = _run_raw_gate(
                        unit_identity=identity,
                        dataset_id=dataset_id,
                        seed=seed,
                        cache_root=cache_root,
                        split_build=Path(split_build),
                        archive=archive,
                        staging=staging,
                        source_report=source_report,
                        split_report=split_report,
                        gate_a=gate_a,
                        started=time.monotonic(),
                        observed_cache=observed_cache,
                        revalidate_sources=False,
                    )
                except InsufficientReconstructionEvidence:
                    missing.append(f"{identity} has non-finite aligned effects")
                    break
                except Exception as exc:
                    errors.append(f"{identity} reconstruction failed: {type(exc).__name__}")
                    break
                if report.status != "passed":
                    missing.extend(report.missing_evidence or (f"{identity} mismatch",))
                    break
                write_json_atomic(
                    staging / "units" / identity / "private" / "reconstruction_report.json",
                    report,
                )
                assert (
                    report.task_contract_digest is not None
                    and report.candidate_index_digest is not None
                    and report.evaluator_build_manifest_digest is not None
                )
                unit_evidence.append(
                    PerturbHDScaleUnit(
                        unit_id=identity,
                        reconstruction_report_digest=report.digest,
                        task_contract_digest=report.task_contract_digest,
                        candidate_index_digest=report.candidate_index_digest,
                        evaluator_build_manifest_digest=report.evaluator_build_manifest_digest,
                    )
                )
            if errors or missing:
                break
        try:
            repeated = verify_sources(cache_root, scope="gate-b")
        except Exception:
            errors.append("Gate B source re-verification failed")
        else:
            if repeated.digest != source_report.digest:
                errors.append("Gate B source evidence changed during twelve-unit reconstruction")

    if errors or missing:
        units = staging / "units"
        if units.exists():
            shutil.rmtree(units)
        unit_evidence.clear()
        status = "failed" if errors else "inconclusive"
    else:
        status = "passed"
    report = PerturbHDScaleReport(
        status=status,
        source_registry_digest=registry.digest,
        source_verification_report_digest=source_report.digest,
        split_build_report_digest=split_report.digest if split_report else None,
        conformance_report_digest=gate_a.digest if gate_a else None,
        units=tuple(unit_evidence),
        missing_evidence=tuple(sorted(set(missing))),
        errors=tuple(sorted(set(errors))),
    )
    write_json_atomic(staging / "reports" / "scale-report.json", report)
    _publish_generation(staging, output_root / "scale")
    return report


def _run_raw_gate(
    *,
    unit_identity: str,
    dataset_id: str,
    seed: int,
    cache_root: Path,
    split_build: Path,
    archive: Path,
    staging: Path,
    source_report: PerturbHDSourceVerificationReport,
    split_report: PerturbHDSplitBuildReport,
    gate_a: PerturbHDConformanceReport,
    started: float,
    observed_cache: dict[str, tuple[Any, PerturbHDReconstructionEnvironment]] | None = None,
    revalidate_sources: bool = True,
) -> PerturbHDReconstructionReport:
    registry = load_source_registry()
    entries = {entry.source_id: entry for entry in registry.entries}
    raw_entry = entries[SOURCE_BY_DATASET[dataset_id]]
    gmt_entry = entries["msigdb-h-all-2023-1-hs"]
    split_manifest = load_contract(
        split_build / "splits" / f"{unit_identity}.json",
        PerturbHDSplitManifest,
    )
    split_evidence = {item.unit_id: item for item in split_report.manifests}
    recorded_split = split_evidence.get(unit_identity)
    split_source_report = load_contract(
        split_build / "reports" / "source-verification.json",
        PerturbHDSourceVerificationReport,
    )
    split_receipt = load_contract(
        split_build / "reports" / "split-generation-receipt.json",
        PerturbHDSplitGenerationReceipt,
    )
    validate_owned_split_reference(split_build, split_report, split_receipt)
    receipt_units = {item.unit_id: item for item in split_receipt.units}
    receipt_unit = receipt_units.get(unit_identity)
    source_entries = {item.source_id: item for item in split_source_report.entries}
    source_entry = source_entries.get(SOURCE_BY_DATASET[dataset_id])
    if (
        split_report.status != "passed"
        or split_report.source_registry_digest != registry.digest
        or split_source_report.status != "passed"
        or split_source_report.scope not in {"split-generation", "all"}
        or split_source_report.source_registry_digest != registry.digest
        or split_generation_verification_failure(registry, split_source_report) is not None
        or split_report.source_verification_report_digest != split_source_report.digest
        or split_report.split_generation_receipt_digest != split_receipt.digest
        or split_report.reference_split_build_digest != split_receipt.reference_split_build_digest
        or split_receipt.source_verification_report_digest != split_source_report.digest
        or split_manifest.evidence_source != "official"
        or split_manifest.generator_revision != split_receipt.generator_revision
        or split_manifest.environment_digest != split_receipt.environment_digest
        or recorded_split is None
        or recorded_split.manifest_digest != split_manifest.digest
        or receipt_unit is None
        or receipt_unit.output_manifest_digest != split_manifest.digest
        or source_entry is None
        or source_entry.observed_sha256 is None
        or receipt_unit.input_dataset_digest != source_entry.observed_sha256
    ):
        raise ValueError("representative split manifest is not accepted official evidence")
    if split_manifest.dataset_id != dataset_id or split_manifest.seed != seed:
        raise ValueError("representative split manifest has the wrong unit identity")

    with _verified_source_path(
        source_path(gmt_entry, cache_root),
        expected_size=gmt_entry.expected_size,
        expected_digest=gmt_entry.sha256,
    ) as gmt_path:
        pathways = _read_gmt(gmt_path)
    if len(pathways) != 50:
        raise ValueError("the pinned Hallmark GMT must contain exactly 50 pathways")
    if observed_cache is not None and dataset_id in observed_cache:
        observed, environment = observed_cache[dataset_id]
    else:
        with _verified_source_path(
            source_path(raw_entry, cache_root),
            expected_size=raw_entry.expected_size,
            expected_digest=raw_entry.sha256,
        ) as raw_path:
            observed, environment = _reconstruct_pathway_effects(
                raw_path,
                pathways,
                technical_replicate=dataset_id != "replogle_k562_essential_full",
            )
        if observed_cache is not None:
            observed_cache[dataset_id] = (observed, environment)
    if revalidate_sources:
        repeated_source_report = verify_sources(cache_root, scope=source_report.scope)
        if repeated_source_report.digest != source_report.digest:
            raise RuntimeError("source evidence changed during reconstruction")
    phenotypes = tuple(sorted(pathways))
    candidate_index = _candidate_index(split_manifest, phenotypes)

    with verified_analysis_directory(archive) as (analysis_dir, archive_digest):
        if archive_digest != ANALYSIS_ARCHIVE_DIGEST:
            raise ValueError("raw reconstruction reference is not the pinned archive")
        pd = _pandas()
        split_name = "all" if dataset_id == "replogle_k562_essential_full" else "gem_split_1"
        official_path = analysis_dir / "mean_effects_aucell" / f"{dataset_id}-h.all-{split_name}.pq"
        official = pd.read_parquet(official_path)
        split_column = f"split-{seed}"
        expected_assignments = _split_assignments(official, split_column)
        observed_assignments = {
            member.perturbation: member.split for member in split_manifest.members
        }
        expected_split_digest = canonical_digest(expected_assignments)
        observed_split_digest = canonical_digest(observed_assignments)
        split_match = expected_split_digest == observed_split_digest
        expected = official[official[split_column] == "test"][
            ["pert", "pheno", "mean", "mean_diff"]
        ].copy()
        expected = _sort_effect_rows(expected)
        official_index = PerturbHDCandidateIndex(
            unit_id=unit_identity,
            rows=tuple(
                CandidateIndexRow(position=position, pert=row.pert, pheno=row.pheno)
                for position, row in enumerate(expected.itertuples(index=False))
            ),
        )
        replay = load_official_unit(analysis_dir, dataset_id, seed)

    observed = observed[
        observed["pert"].isin(split_manifest.test_perturbations)
        & observed["pheno"].isin(phenotypes)
    ][["pert", "pheno", "mean", "mean_diff"]]
    observed = _sort_effect_rows(observed)
    if not _effects_are_finite(expected) or not _effects_are_finite(observed):
        raise InsufficientReconstructionEvidence("aligned effects contain non-finite values")
    expected_keys = list(zip(expected["pert"], expected["pheno"], strict=True))
    observed_keys = list(zip(observed["pert"], observed["pheno"], strict=True))
    expected_keys_digest = canonical_digest(expected_keys)
    observed_keys_digest = canonical_digest(observed_keys)
    pathway_rows_match = expected_keys == observed_keys
    if pathway_rows_match:
        delta = (expected["mean_diff"] - observed["mean_diff"]).abs()
        max_error = float(delta.max()) if len(delta) else math.inf
    else:
        max_error = None
    expected_labels = _insert_hits(expected)
    observed_labels = _insert_hits(observed)
    expected_hit_count = int(expected_labels["hit"].sum())
    observed_hit_count = int(observed_labels["hit"].sum())
    expected_hit_digest = canonical_digest(
        [
            (str(perturbation), str(phenotype), bool(hit))
            for perturbation, phenotype, hit in zip(
                expected_labels["pert"],
                expected_labels["pheno"],
                expected_labels["hit"],
                strict=True,
            )
        ]
    )
    observed_hit_digest = canonical_digest(
        [
            (str(perturbation), str(phenotype), bool(hit))
            for perturbation, phenotype, hit in zip(
                observed_labels["pert"],
                observed_labels["pheno"],
                observed_labels["hit"],
                strict=True,
            )
        ]
    )
    hit_assignments_match = expected_hit_digest == observed_hit_digest

    comparison = PerturbHDReconstructionComparison(
        split_members=len(split_manifest.members),
        pathway_count=len(phenotypes),
        expected_pathway_rows=len(expected),
        observed_pathway_rows=len(observed),
        expected_pathway_keys_digest=expected_keys_digest,
        observed_pathway_keys_digest=observed_keys_digest,
        expected_split_membership_digest=expected_split_digest,
        observed_split_membership_digest=observed_split_digest,
        expected_candidate_index_digest=official_index.digest,
        observed_candidate_index_digest=candidate_index.digest,
        expected_hit_assignments_digest=expected_hit_digest,
        observed_hit_assignments_digest=observed_hit_digest,
        formal_candidate_rows=len(candidate_index.rows),
        official_replay_rows=len(replay.labels),
        expected_hit_count=expected_hit_count,
        observed_hit_count=observed_hit_count,
        max_abs_effect_error=max_error,
        effect_tolerance=EFFECT_TOLERANCE,
        split_membership_match=split_match,
        pathway_rows_match=pathway_rows_match,
        effects_match=max_error is not None and max_error <= EFFECT_TOLERANCE,
        hit_counts_match=expected_hit_count == observed_hit_count,
        hit_assignments_match=hit_assignments_match,
        candidate_index_match=candidate_index.digest == official_index.digest,
    )
    if not comparison.passed:
        return PerturbHDReconstructionReport(
            status="inconclusive",
            classification="insufficient-evidence",
            unit_id=unit_identity,
            source_registry_digest=registry.digest,
            source_verification_report_digest=source_report.digest,
            split_build_report_digest=split_report.digest,
            conformance_report_digest=gate_a.digest,
            environment=environment,
            resources=_resource_usage(started, staging),
            comparison=comparison,
            missing_evidence=("classification of the raw-to-official reconstruction mismatch",),
        )

    unit_root = staging / "units" / unit_identity
    public_root = unit_root / "public"
    private_root = unit_root / "private"
    write_json_atomic(public_root / "candidate_index.json", candidate_index)
    write_json_atomic(public_root / "split_manifest.json", split_manifest)
    public_tasks = "".join(
        json.dumps(
            {"row_id": str(row.position), "pert": row.pert, "pheno": row.pheno},
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
        for row in candidate_index.rows
    )
    public_root.mkdir(parents=True, exist_ok=True)
    (public_root / "public_tasks.jsonl").write_text(public_tasks, encoding="utf-8")
    private_root.mkdir(parents=True, exist_ok=True)
    observed[["pert", "pheno", "mean", "mean_diff"]].to_parquet(
        private_root / "effects.parquet", index=False
    )
    observed_labels[["pert", "pheno", "hit", "hit_threshold"]].to_parquet(
        private_root / "labels.parquet", index=False
    )

    package = TaskPackage(
        task_id=unit_identity,
        upstream_revision=UPSTREAM_REVISION,
        split=f"simulation-seed-{seed}",
        evaluation_index=tuple(row.key for row in candidate_index.rows),
        evaluator_contract_digest=PERTURBHD_EVALUATOR_CONTRACT_DIGEST,
        datasets=(dataset_id,),
        budget_fraction=0.05,
        fdr_target=0.20,
    )
    task_contract = PerturbHDTaskContract(
        unit_id=unit_identity,
        dataset_id=dataset_id,
        cell_line=CELL_LINES[dataset_id],
        split_seed=seed,
        replicate_mode=(
            "biological" if dataset_id == "replogle_k562_essential_full" else "technical"
        ),
        upstream_revision=UPSTREAM_REVISION,
        source_registry_digest=registry.digest,
        phenotype_collection="MSigDB-2023.1.Hs-h.all",
        split_manifest_digest=split_manifest.digest,
        candidate_index_digest=candidate_index.digest,
        candidate_index_rows=len(candidate_index.rows),
        evaluator_contract_digest=PERTURBHD_EVALUATOR_CONTRACT_DIGEST,
        task_package_digest=package.digest,
        public_field_allowlist=PUBLIC_FIELDS,
        protected_field_list=PROTECTED_FIELDS,
        test_perturbation_ids=split_manifest.test_perturbations,
        phenotype_ids=phenotypes,
    )
    write_json_atomic(public_root / "task_contract.json", task_contract)
    build_manifest = PerturbHDEvaluatorBuildManifest(
        unit_id=unit_identity,
        task_contract_digest=task_contract.digest,
        candidate_index_digest=candidate_index.digest,
        split_manifest_digest=split_manifest.digest,
        source_registry_digest=registry.digest,
        evaluator_contract_digest=PERTURBHD_EVALUATOR_CONTRACT_DIGEST,
        effects_digest=file_digest(private_root / "effects.parquet"),
        labels_digest=file_digest(private_root / "labels.parquet"),
        row_count=len(candidate_index.rows),
    )
    write_json_atomic(private_root / "evaluator_build_manifest.json", build_manifest)
    return PerturbHDReconstructionReport(
        status="passed",
        classification="none",
        unit_id=unit_identity,
        source_registry_digest=registry.digest,
        source_verification_report_digest=source_report.digest,
        split_build_report_digest=split_report.digest,
        conformance_report_digest=gate_a.digest,
        environment=environment,
        resources=_resource_usage(started, staging),
        comparison=comparison,
        task_contract_digest=task_contract.digest,
        candidate_index_digest=candidate_index.digest,
        evaluator_build_manifest_digest=build_manifest.digest,
    )


def _reconstruct_pathway_effects(
    raw_path: Path,
    pathways: dict[str, tuple[str, ...]],
    *,
    technical_replicate: bool,
):
    try:
        import anndata
        import scanpy as sc
        from ctxcore.genesig import GeneSignature
        from pyscenic.aucell import aucell
        from sklearn.model_selection import train_test_split
    except ImportError as exc:
        raise RuntimeError(
            "raw Gate B requires the reviewed PerturbHD reconstruction environment"
        ) from exc

    adata = anndata.read_h5ad(raw_path)
    required_obs = {"gene", "gem_group"}
    if not required_obs.issubset(adata.obs) or "gene_name" not in adata.var:
        raise ValueError("raw HepG2 H5AD lacks required gene/gem_group/gene_name fields")
    sc.pp.filter_cells(adata, min_counts=1000)
    sc.pp.filter_cells(adata, min_genes=500)
    sc.pp.filter_genes(adata, min_cells=5)
    counts = adata.obs["gene"].value_counts()
    adata = adata[adata.obs["gene"].isin(counts[counts >= 20].index)].copy()
    sc.pp.normalize_total(adata, target_sum=1e4)
    sc.pp.log1p(adata)
    sc.pp.highly_variable_genes(adata, n_top_genes=5000, subset=True)
    if technical_replicate:
        gem_groups, _ = train_test_split(
            adata.obs["gem_group"].unique(), train_size=0.5, random_state=0
        )
        adata = adata[adata.obs["gem_group"].isin(set(gem_groups))].copy()
    expression = adata.to_df()
    expression.columns = adata.var["gene_name"].astype(str)
    expression_genes = set(expression.columns)
    signatures = [
        GeneSignature(
            name=name,
            gene2weight={gene: 1.0 for gene in genes if gene in expression_genes},
        )
        for name, genes in pathways.items()
        if any(gene in expression_genes for gene in genes)
    ]
    results = aucell(expression, signatures, seed=0, num_workers=1)
    results["pert"] = adata.obs["gene"].to_numpy()
    means = results.groupby("pert", observed=True).mean()
    if "non-targeting" not in means.index:
        raise ValueError("processed raw data has no non-targeting control")
    differences = means - means.loc["non-targeting"]
    pd = _pandas()
    mean_rows = pd.melt(means.reset_index(), id_vars="pert", var_name="pheno", value_name="mean")
    effect_rows = pd.melt(
        differences.reset_index(),
        id_vars="pert",
        var_name="pheno",
        value_name="mean_diff",
    )
    frame = mean_rows.merge(effect_rows, on=["pert", "pheno"])
    frame = frame[frame["pert"] != "non-targeting"].reset_index(drop=True)
    environment = PerturbHDReconstructionEnvironment(
        python=platform.python_version(),
        numpy=version("numpy"),
        pandas=version("pandas"),
        anndata=version("anndata"),
        scanpy=version("scanpy"),
        scikit_learn=version("scikit-learn"),
        pyscenic=version("pyscenic"),
        ctxcore=version("ctxcore"),
        worker_count=1,
        aucell_seed=0,
        dtype=str(expression.dtypes.iloc[0]),
    )
    return frame, environment


@contextmanager
def _verified_source_path(
    path: Path,
    *,
    expected_size: int | None,
    expected_digest: str | None,
):
    if expected_size is None or expected_digest is None:
        raise ValueError("raw reconstruction source lacks a reviewed content pin")
    try:
        before = os.lstat(path)
    except OSError as exc:
        raise FileNotFoundError("raw reconstruction source is missing") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise ValueError("raw reconstruction source is not a regular file")
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise RuntimeError("raw reconstruction source changed while opening") from exc
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise RuntimeError("raw reconstruction source changed while opening")
        if opened.st_size != expected_size:
            raise ValueError("raw reconstruction source size does not match its pin")
        digest = hashlib.sha256()
        while chunk := os.read(descriptor, 1024 * 1024):
            digest.update(chunk)
        if f"sha256:{digest.hexdigest()}" != expected_digest:
            raise ValueError("raw reconstruction source digest does not match its pin")
        os.lseek(descriptor, 0, os.SEEK_SET)
        descriptor_root = Path("/proc/self/fd")
        if not descriptor_root.is_dir():
            descriptor_root = Path("/dev/fd")
        yield descriptor_root / str(descriptor)
        after = os.fstat(descriptor)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
        ):
            raise RuntimeError("raw reconstruction source changed while in use")
    finally:
        os.close(descriptor)


def _read_gmt(path: Path) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        fields = line.rstrip().split("\t")
        if len(fields) < 3 or not fields[0] or any(not gene for gene in fields[2:]):
            raise ValueError(f"invalid GMT record at line {line_number}")
        if fields[0] in result:
            raise ValueError(f"duplicate GMT pathway at line {line_number}")
        result[fields[0]] = tuple(fields[2:])
    if not result:
        raise ValueError("GMT file is empty")
    return result


def _candidate_index(
    split: PerturbHDSplitManifest,
    phenotypes: tuple[str, ...],
) -> PerturbHDCandidateIndex:
    pairs = (
        (perturbation, phenotype)
        for perturbation in split.test_perturbations
        for phenotype in phenotypes
    )
    rows = tuple(
        CandidateIndexRow(position=position, pert=perturbation, pheno=phenotype)
        for position, (perturbation, phenotype) in enumerate(pairs)
    )
    return PerturbHDCandidateIndex(unit_id=split.unit_id, rows=rows)


def _split_assignments(frame: Any, column: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for perturbation, values in frame.groupby("pert", observed=True)[column]:
        present = tuple(sorted(set(value for value in values if isinstance(value, str))))
        if not present:
            continue
        if len(present) != 1 or present[0] not in {"train", "val", "test"}:
            raise ValueError("official artifact contains ambiguous split membership")
        result[str(perturbation)] = present[0]
    return result


def _insert_hits(frame: Any) -> Any:
    result = frame.copy()
    result["hit_threshold"] = result.groupby("pheno", observed=True)["mean_diff"].transform(
        _hit_threshold
    )
    result["hit"] = result["mean_diff"] >= result["hit_threshold"]
    return result


def _effects_are_finite(frame: Any) -> bool:
    return all(
        math.isfinite(float(value)) for column in ("mean", "mean_diff") for value in frame[column]
    )


def _sort_effect_rows(frame: Any) -> Any:
    result = frame.copy()
    result["pert"] = result["pert"].astype("string")
    result["pheno"] = result["pheno"].astype("string")
    return result.sort_values(["pert", "pheno"]).reset_index(drop=True)


def _hit_threshold(values: Any) -> float:
    count = max(1, math.floor(0.02 * len(values)))
    return float(values.nlargest(count).min())


def _pandas() -> Any:
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("PerturbHD reconstruction requires pandas and pyarrow") from exc
    return pd


def _resource_usage(started: float, root: Path) -> PerturbHDResourceUsage:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_bytes = int(peak if platform.system() == "Darwin" else peak * 1024)
    output_bytes = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
    return PerturbHDResourceUsage(
        elapsed_seconds=time.monotonic() - started,
        peak_rss_bytes=peak_bytes,
        output_bytes=output_bytes,
        cpu_count=os.cpu_count() or 1,
        gpu_used=False,
    )


def _publish_generation(staging: Path, destination: Path) -> None:
    try:
        metadata = os.lstat(destination)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("reconstruction destination must be a real directory")
    commit_directory(staging, destination, replace=True)


__all__ = [
    "EFFECT_TOLERANCE",
    "PERTURBHD_EVALUATOR_CONTRACT_DIGEST",
    "REPRESENTATIVE_UNIT",
    "run_all_unit_reconstruction",
    "run_representative_reconstruction",
]
