"""Verify PerturbHD sources and build split evidence from those attestations."""

from __future__ import annotations

import errno
import fcntl
import hashlib
import importlib.resources
import io
import json
import os
import pickle
import platform
import re
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import uuid
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from alphadiana.data_preprocess.io import commit_directory

from .conformance import ANALYSIS_ARCHIVE_DIGEST, verified_analysis_directory
from .contracts import (
    DATASET_IDS,
    GATE_A_SOURCE_IDS,
    GATE_B_SOURCE_IDS,
    REPRESENTATIVE_SOURCE_IDS,
    SOURCE_IDS,
    SPLIT_GENERATION_SOURCE_IDS,
    PerturbHDSourceEntry,
    PerturbHDSourceRegistry,
    PerturbHDSourceVerificationReport,
    PerturbHDSplitBuildReport,
    PerturbHDSplitGenerationReceipt,
    PerturbHDSplitManifest,
    SourceVerificationEntry,
    SplitManifestEvidence,
    SplitMember,
    canonical_digest,
    load_contract,
    unit_id,
)

_REGISTRY_RESOURCE = "source_registry_v1.json"
_ARTIFACT_SPLIT_REVISION = "alphaapollo-perturbhd-artifact-splits-v1"
_IMPORTED_SPLIT_REVISION = "imported-cell-gears-split-pickle-v1"
_MAX_SPLIT_PICKLE_BYTES = 16 * 1024 * 1024
_FIGSHARE_STORAGE_HOST = "44c1cec316ec56bca76dfd65d2882b20.r2.cloudflarestorage.com"
_ALLOWED_DOWNLOAD_HOST_SUFFIXES = (
    "amazonaws.com",
    "broadinstitute.org",
    "figshare.com",
    "nih.gov",
    "dataverse.harvard.edu",
)


class _RestrictedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _require_allowed_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def load_source_registry() -> PerturbHDSourceRegistry:
    resource = importlib.resources.files(__package__).joinpath(_REGISTRY_RESOURCE)
    payload = resource.read_bytes()
    try:
        json.loads(payload, object_pairs_hook=_reject_duplicate_json_pairs)
        return PerturbHDSourceRegistry.model_validate_json(payload)
    except ValueError as exc:
        raise ValueError(f"cannot read PerturbHD source registry: {exc}") from exc


def source_path(entry: PerturbHDSourceEntry, cache_root: Path) -> Path:
    if entry.filename is None:
        raise ValueError(f"source {entry.source_id} is a revision, not a file")
    return Path(cache_root).expanduser().resolve() / "downloads" / entry.source_id / entry.filename


def validate_owned_split_reference(
    split_build: Path,
    split_report: PerturbHDSplitBuildReport,
    split_receipt: PerturbHDSplitGenerationReceipt,
) -> None:
    """Resolve every owned manifest to the published pinned-archive reference."""

    split_build = Path(split_build)
    reference_root = split_build / "reference"
    reference_report = load_contract(
        reference_root / "reports" / "split-build.json",
        PerturbHDSplitBuildReport,
    )
    if (
        reference_report.digest != split_receipt.reference_split_build_digest
        or split_report.reference_split_build_digest != reference_report.digest
        or reference_report.status != "inconclusive"
        or reference_report.analysis_archive_digest != ANALYSIS_ARCHIVE_DIGEST
        or reference_report.source_registry_digest != split_report.source_registry_digest
        or {item.evidence_source for item in reference_report.manifests} != {"artifact-derived"}
    ):
        raise ValueError("owned split reference report does not match its receipt")
    owned_evidence = {item.unit_id: item for item in split_report.manifests}
    reference_evidence = {item.unit_id: item for item in reference_report.manifests}
    expected_units = {
        unit_id(dataset_id, seed) for dataset_id in DATASET_IDS for seed in range(1, 4)
    }
    if set(owned_evidence) != expected_units or set(reference_evidence) != expected_units:
        raise ValueError("owned split reference does not contain exactly twelve units")
    for identity in sorted(expected_units):
        owned_manifest = load_contract(
            split_build / "splits" / f"{identity}.json",
            PerturbHDSplitManifest,
        )
        reference_manifest = load_contract(
            reference_root / "splits" / f"{identity}.json",
            PerturbHDSplitManifest,
        )
        owned = owned_evidence[identity]
        reference = reference_evidence[identity]
        if (
            owned.manifest_digest != owned_manifest.digest
            or owned.reference_manifest_digest != reference_manifest.digest
            or owned.membership_match is not True
            or reference.manifest_digest != reference_manifest.digest
            or reference.member_count != len(reference_manifest.members)
            or reference_manifest.evidence_source != "artifact-derived"
            or owned_manifest.members != reference_manifest.members
        ):
            raise ValueError("owned split manifest does not match its published reference")


def acquire_source(source_id: str, cache_root: Path) -> Path:
    registry = load_source_registry()
    entries = {entry.source_id: entry for entry in registry.entries}
    if source_id not in entries:
        raise ValueError(f"unknown PerturbHD source {source_id!r}")
    entry = entries[source_id]
    if entry.filename is None:
        raise ValueError(f"source {source_id} is revision-pinned and has no downloadable file")
    if entry.identity_status != "verified" or entry.sha256 is None or entry.expected_size is None:
        raise ValueError(f"source {source_id} has no reviewed content pin")
    if entry.license_status == "incompatible" or entry.policy.user_supplied:
        raise ValueError(f"source {source_id} cannot be acquired automatically under its policy")
    destination = source_path(entry, cache_root)
    with _source_directory(cache_root, entry.source_id, create=True) as directory:
        with _source_acquisition_lock(directory):
            _acquire_source_at(entry, source_id, directory)
    return destination


def _acquire_source_at(entry: PerturbHDSourceEntry, source_id: str, directory: int) -> None:
    assert entry.filename is not None
    assert entry.expected_size is not None and entry.sha256 is not None
    try:
        size, digest = _observe_file_at(directory, entry.filename)
    except FileNotFoundError:
        pass
    else:
        _verify_observation(entry, size, digest)
        return
    temporary = f".{entry.filename}.{uuid.uuid4().hex}.part"
    descriptor = os.open(
        temporary,
        os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0),
        0o600,
        dir_fd=directory,
    )
    published = False
    validated = False
    opened: os.stat_result | None = None
    try:
        _require_allowed_download_url(entry.uri)
        request = urllib.request.Request(
            entry.uri,
            headers={"User-Agent": "AlphaApollo-PerturbHD/1.0"},
        )
        opener = urllib.request.build_opener(_RestrictedRedirectHandler())
        with (
            opener.open(request, timeout=120) as response,
            os.fdopen(descriptor, "wb", closefd=False) as out,
        ):
            _require_allowed_download_url(response.geturl())
            content_length = response.headers.get("Content-Length")
            if content_length is not None and int(content_length) != entry.expected_size:
                raise ValueError(f"source {source_id} Content-Length does not match its pin")
            downloaded = 0
            while chunk := response.read(1024 * 1024):
                downloaded += len(chunk)
                if downloaded > entry.expected_size:
                    raise ValueError(f"source {source_id} exceeds its pinned size")
                out.write(chunk)
        os.fsync(descriptor)
        size, digest, opened = _observe_open_file(descriptor)
        _verify_observation(entry, size, digest)
        named = os.stat(temporary, dir_fd=directory, follow_symlinks=False)
        if (named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino):
            raise RuntimeError(f"source {source_id} changed before publication")
        os.replace(
            temporary,
            entry.filename,
            src_dir_fd=directory,
            dst_dir_fd=directory,
        )
        published = True
        named = os.stat(entry.filename, dir_fd=directory, follow_symlinks=False)
        if (named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino):
            raise RuntimeError(f"source {source_id} changed during publication")
        published_size, published_digest = _observe_file_at(directory, entry.filename)
        _verify_observation(entry, published_size, published_digest)
        validated = True
    finally:
        os.close(descriptor)
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass
        if published and not validated and opened is not None:
            _unlink_if_inode(directory, entry.filename, opened)


@contextmanager
def _source_acquisition_lock(directory: int):
    flags = os.O_RDWR | os.O_CREAT | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(".acquire.lock", flags, 0o600, dir_fd=directory)
    except FileNotFoundError:
        descriptor = os.open(
            ".acquire.lock",
            os.O_RDWR | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=directory,
        )
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("source acquisition lock is not a regular file")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def _unlink_if_inode(directory: int, name: str, expected: os.stat_result) -> None:
    try:
        observed = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    if (observed.st_dev, observed.st_ino) == (expected.st_dev, expected.st_ino):
        os.unlink(name, dir_fd=directory)


def verify_sources(
    cache_root: Path,
    *,
    scope: Literal["gate-a", "gate-b", "representative", "split-generation", "all"] = "all",
) -> PerturbHDSourceVerificationReport:
    registry = load_source_registry()
    selected = {
        "gate-a": set(GATE_A_SOURCE_IDS),
        "gate-b": set(GATE_B_SOURCE_IDS),
        "representative": set(REPRESENTATIVE_SOURCE_IDS),
        "split-generation": set(SPLIT_GENERATION_SOURCE_IDS),
        "all": set(SOURCE_IDS),
    }[scope]
    evidence: list[SourceVerificationEntry] = []
    for entry in registry.entries:
        if entry.source_id not in selected:
            continue
        if entry.license_status == "incompatible":
            evidence.append(
                SourceVerificationEntry(
                    source_id=entry.source_id,
                    status="incompatible",
                    license_id=entry.license_id,
                    reason_code="license_incompatible",
                )
            )
            continue
        if entry.filename is None:
            try:
                revision = _observe_revision(entry, cache_root)
            except FileNotFoundError:
                evidence.append(
                    SourceVerificationEntry(
                        source_id=entry.source_id,
                        status="missing",
                        license_id=entry.license_id,
                        reason_code="checkout_missing",
                    )
                )
                continue
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
                evidence.append(
                    SourceVerificationEntry(
                        source_id=entry.source_id,
                        status="mismatch",
                        license_id=entry.license_id,
                        reason_code="checkout_invalid",
                    )
                )
                continue
            status = "verified"
            reason = None
            if revision != entry.revision or entry.identity_status != "verified":
                status, reason = "mismatch", "revision_mismatch"
            elif entry.license_status != "known":
                status, reason = "unverified", "license_unknown"
            evidence.append(
                SourceVerificationEntry(
                    source_id=entry.source_id,
                    status=status,
                    observed_revision=revision,
                    license_id=entry.license_id,
                    reason_code=reason,
                )
            )
            continue
        try:
            with _source_directory(cache_root, entry.source_id, create=False) as directory:
                size, digest = _observe_file_at(directory, entry.filename)
        except FileNotFoundError:
            evidence.append(
                SourceVerificationEntry(
                    source_id=entry.source_id,
                    status="missing",
                    license_id=entry.license_id,
                    reason_code="file_missing",
                )
            )
            continue
        except (RuntimeError, ValueError):
            evidence.append(
                SourceVerificationEntry(
                    source_id=entry.source_id,
                    status="mismatch",
                    license_id=entry.license_id,
                    reason_code="unsafe_cache_path",
                )
            )
            continue
        if entry.identity_status != "verified" or entry.sha256 is None:
            evidence.append(
                SourceVerificationEntry(
                    source_id=entry.source_id,
                    status="unverified",
                    observed_size=size,
                    observed_sha256=digest,
                    license_id=entry.license_id,
                    reason_code="content_pin_unreviewed",
                )
            )
            continue
        mismatch = size != entry.expected_size or digest != entry.sha256
        status = "mismatch" if mismatch else "verified"
        reason = "content_mismatch" if mismatch else None
        if not mismatch and entry.license_status != "known":
            status, reason = "unverified", "license_unknown"
        evidence.append(
            SourceVerificationEntry(
                source_id=entry.source_id,
                status=status,
                observed_size=size,
                observed_sha256=digest,
                license_id=entry.license_id,
                reason_code=reason,
            )
        )
    states = {entry.status for entry in evidence}
    status = "passed"
    if states & {"mismatch", "incompatible"}:
        status = "failed"
    elif states & {"missing", "unverified"}:
        status = "inconclusive"
    return PerturbHDSourceVerificationReport(
        scope=scope,
        status=status,
        source_registry_digest=registry.digest,
        entries=tuple(evidence),
    )


def build_artifact_split_manifests(
    archive: Path,
    output_root: Path,
) -> PerturbHDSplitBuildReport:
    registry = load_source_registry()
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".perturbhd-split-build-", dir=output_root))
    split_dir = staging / "splits"
    evidence: list[SplitManifestEvidence] = []
    errors: list[str] = []
    try:
        with verified_analysis_directory(archive) as (analysis_dir, archive_digest):
            environment_digest = canonical_digest(
                {
                    "generator": _ARTIFACT_SPLIT_REVISION,
                    "archive": archive_digest,
                    "python": platform.python_version(),
                    "pandas": _package_version("pandas"),
                    "pyarrow": _package_version("pyarrow"),
                }
            )
            for dataset_id in DATASET_IDS:
                split_name = (
                    "all" if dataset_id == "replogle_k562_essential_full" else "gem_split_1"
                )
                path = analysis_dir / "mean_effects_aucell" / f"{dataset_id}-h.all-{split_name}.pq"
                try:
                    frame = _read_split_frame(path)
                    for seed in (1, 2, 3):
                        manifest = _split_manifest(
                            frame,
                            dataset_id=dataset_id,
                            seed=seed,
                            environment_digest=environment_digest,
                        )
                        write_json_atomic(split_dir / f"{manifest.unit_id}.json", manifest)
                        counts = {name: 0 for name in ("train", "val", "test")}
                        for member in manifest.members:
                            counts[member.split] += 1
                        evidence.append(
                            SplitManifestEvidence(
                                unit_id=manifest.unit_id,
                                manifest_digest=manifest.digest,
                                member_count=len(manifest.members),
                                train_count=counts["train"],
                                val_count=counts["val"],
                                test_count=counts["test"],
                                evidence_source=manifest.evidence_source,
                            )
                        )
                except Exception as exc:
                    errors.append(f"{dataset_id}: {_public_error_code(exc)}")
            status = "inconclusive" if len(evidence) == 12 and not errors else "failed"
            report = PerturbHDSplitBuildReport(
                status=status,
                source_registry_digest=registry.digest,
                analysis_archive_digest=archive_digest,
                manifests=tuple(evidence),
                errors=tuple(errors),
                missing_evidence=(
                    "raw cell-gears 0.1.2 split generation and normalized membership parity",
                )
                if not errors
                else (),
            )
        write_json_atomic(staging / "reports" / "split-build.json", report)
        _publish_split_build(staging, output_root / "split-build")
        return report
    except BaseException:
        _remove_tree(staging)
        raise


def build_imported_split_manifests(
    split_root: Path,
    source_verification_report: Path,
    reference_split_build: Path,
    output_root: Path,
    *,
    environment_digest: str,
) -> PerturbHDSplitBuildReport:
    registry = load_source_registry()
    verification = load_contract(
        source_verification_report,
        PerturbHDSourceVerificationReport,
    )
    if verification.source_registry_digest != registry.digest:
        raise ValueError("source verification report does not match the packaged registry")
    verification_failure = gate_b_verification_failure(registry, verification)
    reference_root = Path(reference_split_build).expanduser().resolve()
    reference_report = load_contract(
        reference_root / "reports" / "split-build.json",
        PerturbHDSplitBuildReport,
    )
    if (
        reference_report.status != "inconclusive"
        or len(reference_report.manifests) != 12
        or {item.evidence_source for item in reference_report.manifests} != {"artifact-derived"}
    ):
        raise ValueError("reference split build must contain 12 artifact-derived manifests")
    if reference_report.analysis_archive_digest != ANALYSIS_ARCHIVE_DIGEST:
        raise ValueError("reference split build does not use the pinned analysis archive")
    if reference_report.source_registry_digest != registry.digest:
        raise ValueError("reference split build does not match the packaged registry")
    reference_evidence = {item.unit_id: item for item in reference_report.manifests}
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".perturbhd-split-build-", dir=output_root))
    evidence: list[SplitManifestEvidence] = []
    errors: list[str] = []
    missing: list[str] = []
    try:
        verification_contradiction = _source_verification_contradiction(
            registry,
            verification,
            GATE_B_SOURCE_IDS,
        )
        if verification_contradiction is not None:
            errors.append(verification_contradiction)
        elif verification_failure is not None:
            missing.append(verification_failure)
        elif verification.status != "passed":
            missing.append("a passed source verification report for the raw split inputs")
        else:
            for dataset_id in DATASET_IDS:
                for seed in (1, 2, 3):
                    split_path = (
                        Path(split_root).expanduser().resolve()
                        / dataset_id
                        / "splits"
                        / f"{dataset_id}_simulation_{seed}_0.75.pkl"
                    )
                    try:
                        assignments = _read_official_split_pickle(split_path)
                        manifest = _imported_split_manifest(
                            assignments,
                            dataset_id=dataset_id,
                            seed=seed,
                            environment_digest=environment_digest,
                        )
                        reference = load_contract(
                            reference_root / "splits" / f"{manifest.unit_id}.json",
                            PerturbHDSplitManifest,
                        )
                        if reference.evidence_source != "artifact-derived":
                            raise ValueError("reference split manifest is not artifact-derived")
                        recorded = reference_evidence.get(manifest.unit_id)
                        if recorded is None:
                            raise ValueError("reference split report is missing the unit")
                        reference_counts = {name: 0 for name in ("train", "val", "test")}
                        for member in reference.members:
                            reference_counts[member.split] += 1
                        if (
                            reference.unit_id != manifest.unit_id
                            or reference.digest != recorded.manifest_digest
                            or len(reference.members) != recorded.member_count
                            or reference_counts["train"] != recorded.train_count
                            or reference_counts["val"] != recorded.val_count
                            or reference_counts["test"] != recorded.test_count
                        ):
                            raise ValueError("reference split manifest does not match its report")
                        if reference.members != manifest.members:
                            raise ValueError(
                                "normalized split membership differs from the reference"
                            )
                        write_json_atomic(
                            staging / "splits" / f"{manifest.unit_id}.json",
                            manifest,
                        )
                        counts = {name: 0 for name in ("train", "val", "test")}
                        for member in manifest.members:
                            counts[member.split] += 1
                        evidence.append(
                            SplitManifestEvidence(
                                unit_id=manifest.unit_id,
                                manifest_digest=manifest.digest,
                                member_count=len(manifest.members),
                                train_count=counts["train"],
                                val_count=counts["val"],
                                test_count=counts["test"],
                                evidence_source="imported",
                            )
                        )
                    except Exception as exc:
                        errors.append(f"{unit_id(dataset_id, seed)}: {_public_error_code(exc)}")
        if len(evidence) == 12 and not errors:
            missing.append("owned cell-gears 0.1.2 split-generation receipt")
        status = "failed" if errors else "inconclusive"
        report = PerturbHDSplitBuildReport(
            status=status,
            source_registry_digest=registry.digest,
            source_verification_report_digest=verification.digest,
            reference_split_build_digest=reference_report.digest,
            manifests=tuple(evidence),
            errors=tuple(errors),
            missing_evidence=tuple(missing),
        )
        write_json_atomic(staging / "reports" / "source-verification.json", verification)
        write_json_atomic(staging / "reports" / "split-build.json", report)
        _publish_split_build(staging, output_root / "split-build")
        return report
    except BaseException:
        _remove_tree(staging)
        raise


def gate_b_verification_failure(
    registry: PerturbHDSourceRegistry,
    verification: PerturbHDSourceVerificationReport,
) -> str | None:
    return _source_verification_failure(
        registry,
        verification,
        source_ids=GATE_B_SOURCE_IDS,
        accepted_scopes={"gate-b", "all"},
        scope_name="Gate B",
    )


def representative_verification_failure(
    registry: PerturbHDSourceRegistry,
    verification: PerturbHDSourceVerificationReport,
) -> str | None:
    return _source_verification_failure(
        registry,
        verification,
        source_ids=REPRESENTATIVE_SOURCE_IDS,
        accepted_scopes={"representative", "all"},
        scope_name="representative Gate B",
    )


def split_generation_verification_failure(
    registry: PerturbHDSourceRegistry,
    verification: PerturbHDSourceVerificationReport,
) -> str | None:
    return _source_verification_failure(
        registry,
        verification,
        source_ids=SPLIT_GENERATION_SOURCE_IDS,
        accepted_scopes={"split-generation", "all"},
        scope_name="split generation",
    )


def _source_verification_failure(
    registry: PerturbHDSourceRegistry,
    verification: PerturbHDSourceVerificationReport,
    *,
    source_ids: tuple[str, ...],
    accepted_scopes: set[str],
    scope_name: str,
) -> str | None:
    if verification.scope not in accepted_scopes:
        return f"source verification scope does not cover {scope_name}"
    registry_entries = {entry.source_id: entry for entry in registry.entries}
    observations = {entry.source_id: entry for entry in verification.entries}
    for source_id in source_ids:
        source = registry_entries[source_id]
        observed = observations.get(source_id)
        if source.identity_status != "verified" or source.license_status != "known":
            return f"source registry has no reviewed identity and license for {source_id}"
        if observed is None or observed.status != "verified":
            return f"source verification did not verify {source_id}"
        if observed.license_id != source.license_id:
            return f"source verification license does not match {source_id}"
        if source.filename is None:
            if observed.observed_revision != source.revision:
                return f"source verification revision does not match {source_id}"
        elif (
            observed.observed_size != source.expected_size
            or observed.observed_sha256 != source.sha256
        ):
            return f"source verification bytes do not match {source_id}"
    return None


def _source_verification_contradiction(
    registry: PerturbHDSourceRegistry,
    verification: PerturbHDSourceVerificationReport,
    source_ids: tuple[str, ...],
) -> str | None:
    registry_entries = {entry.source_id: entry for entry in registry.entries}
    observations = {entry.source_id: entry for entry in verification.entries}
    for source_id in source_ids:
        source = registry_entries[source_id]
        observed = observations.get(source_id)
        if observed is None:
            continue
        if observed.status in {"mismatch", "incompatible"}:
            return f"source verification reports a contradiction for {source_id}"
        if (
            source.license_id is not None
            and observed.license_id is not None
            and observed.license_id != source.license_id
        ):
            return f"source verification license does not match {source_id}"
        if source.filename is None:
            if (
                source.revision is not None
                and observed.observed_revision is not None
                and observed.observed_revision != source.revision
            ):
                return f"source verification revision does not match {source_id}"
        elif (
            source.expected_size is not None
            and observed.observed_size is not None
            and observed.observed_size != source.expected_size
        ) or (
            source.sha256 is not None
            and observed.observed_sha256 is not None
            and observed.observed_sha256 != source.sha256
        ):
            return f"source verification bytes do not match {source_id}"
    return None


def write_json_atomic(path: Path, model: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        payload = model.model_dump(mode="json") if hasattr(model, "model_dump") else model
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def _split_manifest(
    frame: Any,
    *,
    dataset_id: str,
    seed: int,
    environment_digest: str,
) -> PerturbHDSplitManifest:
    column = f"split-{seed}"
    if column not in frame:
        raise ValueError(f"split source has no {column}")
    assignments: list[SplitMember] = []
    for perturbation, values in frame.groupby("pert", observed=True)[column]:
        missing = values.isna()
        if missing.all():
            continue
        if missing.any():
            raise ValueError(f"perturbation {perturbation!r} has partial {column} values")
        unique = set(values)
        if len(unique) != 1:
            raise ValueError(f"perturbation {perturbation!r} has conflicting {column} values")
        split = unique.pop()
        if split not in {"train", "val", "test"}:
            raise ValueError(
                f"perturbation {perturbation!r} has unsupported {column} value {split!r}"
            )
        assignments.append(SplitMember(perturbation=str(perturbation), split=split))
    return PerturbHDSplitManifest(
        unit_id=unit_id(dataset_id, seed),
        dataset_id=dataset_id,
        seed=seed,
        evidence_source="artifact-derived",
        generator_revision=_ARTIFACT_SPLIT_REVISION,
        environment_digest=environment_digest,
        members=tuple(sorted(assignments, key=lambda item: item.perturbation)),
    )


def _imported_split_manifest(
    assignments: Mapping[str, tuple[str, ...]],
    *,
    dataset_id: str,
    seed: int,
    environment_digest: str,
) -> PerturbHDSplitManifest:
    members: list[SplitMember] = []
    for split in ("train", "val", "test"):
        for condition in assignments[split]:
            perturbation = condition.replace("+ctrl", "").replace("ctrl+", "")
            if perturbation in {"ctrl", "non-targeting"}:
                continue
            members.append(SplitMember(perturbation=perturbation, split=split))
    return PerturbHDSplitManifest(
        unit_id=unit_id(dataset_id, seed),
        dataset_id=dataset_id,
        seed=seed,
        evidence_source="imported",
        generator_revision=_IMPORTED_SPLIT_REVISION,
        environment_digest=environment_digest,
        members=tuple(sorted(members, key=lambda item: item.perturbation)),
    )


def _read_official_split_pickle(path: Path) -> dict[str, tuple[str, ...]]:
    payload = _read_regular_payload(path, max_bytes=_MAX_SPLIT_PICKLE_BYTES)
    stream = io.BytesIO(payload)
    value = _RestrictedUnpickler(stream).load()
    if stream.tell() != len(payload):
        raise ValueError("split pickle contains trailing bytes")
    if not isinstance(value, dict) or set(value) != {"train", "val", "test"}:
        raise ValueError("split pickle requires exactly train, val, and test")
    result: dict[str, tuple[str, ...]] = {}
    for split in ("train", "val", "test"):
        conditions = value[split]
        if not isinstance(conditions, (list, tuple, set)) or any(
            not isinstance(condition, str) or not condition for condition in conditions
        ):
            raise TypeError(f"split pickle {split} members must be non-empty strings")
        result[split] = tuple(sorted(conditions))
    return result


class _RestrictedUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str) -> object:
        raise pickle.UnpicklingError("split pickle may not load global objects")


def _read_split_frame(path: Path) -> Any:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "PerturbHD split reconstruction requires pandas and pyarrow; install `.[data]`"
        ) from exc
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"split source is missing or a symlink: {path.name}")
    columns = ["pert", "split-1", "split-2", "split-3"]
    with pq.ParquetFile(path) as source:
        missing = sorted(set(columns) - set(source.schema_arrow.names))
        if missing:
            raise ValueError(f"split source is missing columns {missing}")
        return source.read(columns=columns).to_pandas()


def _verify_observation(entry: PerturbHDSourceEntry, size: int, digest: str) -> None:
    if size != entry.expected_size:
        raise ValueError(f"source {entry.source_id} size does not match its pin")
    if digest != entry.sha256:
        raise ValueError(f"source {entry.source_id} digest does not match its pin")


@contextmanager
def _source_directory(cache_root: Path, source_id: str, *, create: bool) -> Any:
    root = Path(cache_root).expanduser()
    if create:
        root.mkdir(parents=True, exist_ok=True)
    root = root.resolve(strict=True)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        root_descriptor = os.open(root, flags)
    except OSError as exc:
        raise FileNotFoundError(root) from exc
    try:
        downloads = _open_child_directory(root_descriptor, "downloads", create=create)
        try:
            source = _open_child_directory(downloads, source_id, create=create)
            try:
                yield source
            finally:
                os.close(source)
        finally:
            os.close(downloads)
    finally:
        os.close(root_descriptor)


def _open_child_directory(parent: int, name: str, *, create: bool) -> int:
    if create:
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
    try:
        metadata = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        raise FileNotFoundError(name) from None
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise ValueError(f"source cache parent is not a real directory: {name}")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        return os.open(name, flags, dir_fd=parent)
    except OSError as exc:
        raise RuntimeError(f"source cache parent changed while opening: {name}") from exc


def _observe_file_at(directory: int, name: str) -> tuple[int, str]:
    try:
        metadata = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        raise FileNotFoundError(name) from None
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise ValueError(f"source cache leaf is not a regular file: {name}")
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(name, flags, dir_fd=directory)
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            raise FileNotFoundError(name) from exc
        raise RuntimeError(f"source cache leaf changed while opening: {name}") from exc
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise FileNotFoundError(name)
        digest = hashlib.sha256()
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        after = os.fstat(descriptor)
        if (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
            after.st_ctime_ns,
        ) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
            opened.st_ctime_ns,
        ):
            raise RuntimeError(f"source cache leaf changed while reading: {name}")
        return opened.st_size, f"sha256:{digest.hexdigest()}"
    finally:
        os.close(descriptor)


def _observe_open_file(descriptor: int) -> tuple[int, str, os.stat_result]:
    opened = os.fstat(descriptor)
    if not stat.S_ISREG(opened.st_mode):
        raise ValueError("download target is not a regular file")
    os.lseek(descriptor, 0, os.SEEK_SET)
    digest = hashlib.sha256()
    while chunk := os.read(descriptor, 1024 * 1024):
        digest.update(chunk)
    after = os.fstat(descriptor)
    if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
        opened.st_dev,
        opened.st_ino,
        opened.st_size,
        opened.st_mtime_ns,
        opened.st_ctime_ns,
    ):
        raise RuntimeError("download target changed while verifying")
    return opened.st_size, f"sha256:{digest.hexdigest()}", opened


def _observe_revision(entry: PerturbHDSourceEntry, cache_root: Path) -> str:
    if entry.checkout_path is None:
        raise ValueError("revision source has no checkout path")
    root = Path(cache_root).expanduser().resolve()
    checkout = root / "checkouts" / entry.checkout_path
    try:
        metadata = os.lstat(checkout)
    except OSError as exc:
        raise FileNotFoundError(checkout) from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise ValueError("source checkout must be a real directory")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(checkout, flags)
    except OSError as exc:
        raise RuntimeError("source checkout changed while opening") from exc
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise RuntimeError("source checkout changed while opening")
        prefix = _run_git_at(descriptor, "rev-parse", "--show-prefix")
        if prefix.returncode != 0 or prefix.stdout.strip():
            raise ValueError("source checkout is not a Git worktree root")
        completed = _run_git_at(descriptor, "rev-parse", "HEAD")
        revision = completed.stdout.strip()
        if completed.returncode != 0 or re.fullmatch(r"[0-9a-f]{40}", revision) is None:
            raise ValueError("source checkout has no valid HEAD revision")
        dirty = _run_git_at(descriptor, "status", "--porcelain", "--untracked-files=all")
        if dirty.returncode != 0 or dirty.stdout:
            raise ValueError("source checkout has tracked modifications")
        repeated = _run_git_at(descriptor, "rev-parse", "HEAD")
        if repeated.returncode != 0 or repeated.stdout.strip() != revision:
            raise ValueError("source checkout changed during verification")
        repeated_dirty = _run_git_at(
            descriptor,
            "status",
            "--porcelain",
            "--untracked-files=all",
        )
        if repeated_dirty.returncode != 0 or repeated_dirty.stdout:
            raise ValueError("source checkout changed during verification")
        after = os.lstat(checkout)
        if (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError("source checkout changed during verification")
        return revision
    finally:
        os.close(descriptor)


def _run_git_at(descriptor: int, *arguments: str) -> subprocess.CompletedProcess[str]:
    runner = "import os, sys; os.fchdir(int(sys.argv[1])); os.execvp('git', ['git', *sys.argv[2:]])"
    return subprocess.run(  # noqa: S603 - fixed interpreter and git executable
        [sys.executable, "-c", runner, str(descriptor), *arguments],
        pass_fds=(descriptor,),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _read_regular_payload(path: Path, *, max_bytes: int | None = None) -> bytes:
    try:
        before = os.lstat(path)
    except OSError as exc:
        raise FileNotFoundError(path) from exc
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
        raise FileNotFoundError(path)
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise FileNotFoundError(path) from exc
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise FileNotFoundError(path)
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise RuntimeError(f"source changed while opening: {path.name}")
        if max_bytes is not None and opened.st_size > max_bytes:
            raise ValueError(f"input exceeds the {max_bytes}-byte limit")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            payload = handle.read(max_bytes + 1) if max_bytes is not None else handle.read()
        after = os.fstat(descriptor)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
        ):
            raise RuntimeError(f"source changed while reading: {path.name}")
        if max_bytes is not None and len(payload) > max_bytes:
            raise ValueError(f"input exceeds the {max_bytes}-byte limit")
        return payload
    finally:
        os.close(descriptor)


def _remove_tree(path: Path) -> None:
    import shutil

    if path.exists():
        shutil.rmtree(path)


def _publish_split_build(staging: Path, destination: Path) -> None:
    try:
        metadata = os.lstat(destination)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("split-build destination must be a real directory")
    commit_directory(staging, destination, replace=True)


def _package_version(name: str) -> str:
    from importlib.metadata import version

    return version(name)


def _require_allowed_download_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    figshare_storage = host == _FIGSHARE_STORAGE_HOST and parsed.path.startswith(
        "/figshare-com-storage/"
    )
    allowed_host = figshare_storage or any(
        host == suffix or host.endswith(f".{suffix}") for suffix in _ALLOWED_DOWNLOAD_HOST_SUFFIXES
    )
    if parsed.scheme != "https" or not allowed_host:
        raise ValueError("source redirect is outside the approved HTTPS hosts")


def _public_error_code(exc: BaseException) -> str:
    return f"{type(exc).__name__}: split_input_invalid"


def _reject_duplicate_json_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON object contains duplicate key {key!r}")
        result[key] = value
    return result


__all__ = [
    "acquire_source",
    "build_artifact_split_manifests",
    "build_imported_split_manifests",
    "gate_b_verification_failure",
    "load_source_registry",
    "source_path",
    "split_generation_verification_failure",
    "validate_owned_split_reference",
    "verify_sources",
    "write_json_atomic",
]
