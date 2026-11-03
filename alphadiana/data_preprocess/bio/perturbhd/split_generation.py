"""Generate official GEARS split evidence with the owned, content-bound runner."""

from __future__ import annotations

import hashlib
import importlib
import io
import json
import os
import pickle
import platform
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import BinaryIO

from alphadiana.data_preprocess.io import commit_directory

from .conformance import ANALYSIS_ARCHIVE_DIGEST
from .contracts import (
    DATASET_IDS,
    SPLIT_ENVIRONMENT_DIGEST,
    SPLIT_ENVIRONMENT_IDENTITY,
    SPLIT_RUNNER_REVISION,
    PerturbHDSourceEntry,
    PerturbHDSplitBuildReport,
    PerturbHDSplitGenerationReceipt,
    PerturbHDSplitGenerationUnit,
    PerturbHDSplitManifest,
    SplitManifestEvidence,
    SplitMember,
    canonical_digest,
    load_contract,
    unit_id,
)
from .source_and_splits import (
    build_artifact_split_manifests,
    load_source_registry,
    source_path,
    verify_sources,
    write_json_atomic,
)

_SOURCE_BY_DATASET = {
    "replogle_k562_essential_full": "replogle-k562-essential",
    "replogle_rpe1_essential_full": "replogle-rpe1-essential",
    "nadig_hepg2_essential_full": "nadig-hepg2",
    "nadig_jurkat_essential_full": "nadig-jurkat",
}
_MAX_RESOURCE_BYTES = 16 * 1024 * 1024
_IMPORT_BY_DISTRIBUTION = {
    "anndata": "anndata",
    "cell-gears": "gears",
    "dcor": "dcor",
    "h5py": "h5py",
    "networkx": "networkx",
    "numpy": "numpy",
    "pandas": "pandas",
    "pyarrow": "pyarrow",
    "pydantic": "pydantic",
    "pydantic-core": "pydantic_core",
    "scanpy": "scanpy",
    "scikit-learn": "sklearn",
    "scipy": "scipy",
    "torch": "torch",
    "torch-geometric": "torch_geometric",
    "tqdm": "tqdm",
}


def generate_owned_split_manifests(
    cache_root: Path,
    output_root: Path,
) -> PerturbHDSplitBuildReport:
    """Run cell-gears itself and publish only exact, content-bound split evidence."""

    registry = load_source_registry()
    source_report = verify_sources(cache_root, scope="split-generation")
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix=".perturbhd-owned-splits-", dir=output_root))
    staging = workspace / "publish"
    try:
        write_json_atomic(staging / "reports" / "source-verification.json", source_report)
        if source_report.status != "passed":
            report = PerturbHDSplitBuildReport(
                status="inconclusive",
                source_registry_digest=registry.digest,
                source_verification_report_digest=source_report.digest,
                manifests=(),
                missing_evidence=("passed split-generation source verification",),
            )
            write_json_atomic(staging / "reports" / "split-build.json", report)
            _publish_split_build(staging, output_root / "split-build")
            return report

        runner_revision = _runner_revision()
        if runner_revision != SPLIT_RUNNER_REVISION:
            raise RuntimeError("owned split runner bytes do not match the packaged revision")
        environment_digest = _environment_digest()
        entries = {entry.source_id: entry for entry in registry.entries}
        observations = {entry.source_id: entry for entry in source_report.entries}
        snapshots = workspace / "snapshots"
        reference_root, reference_report = _build_reference(
            entries["analysis-data"],
            cache_root,
            workspace,
            registry.digest,
        )
        shutil.copytree(reference_root, staging / "reference")
        with (
            _verified_source_snapshot(
                entries["gears-gene2go"], cache_root, snapshots
            ) as gene2go_path,
            _verified_source_snapshot(
                entries["gears-essential-pert-genes"], cache_root, snapshots
            ) as essential_genes_path,
        ):
            gene2go, essential_genes = _load_gears_resources(
                gene2go_path,
                essential_genes_path,
            )
        reference_evidence = {item.unit_id: item for item in reference_report.manifests}
        evidence: list[SplitManifestEvidence] = []
        receipt_units: list[PerturbHDSplitGenerationUnit] = []
        for dataset_id in DATASET_IDS:
            source_id = _SOURCE_BY_DATASET[dataset_id]
            observation = observations[source_id]
            assert observation.observed_sha256 is not None
            with _verified_source_snapshot(
                entries[source_id], cache_root, snapshots
            ) as raw_snapshot:
                generated = _generate_dataset_memberships(
                    raw_snapshot,
                    gene2go,
                    essential_genes,
                )
            for seed, members in generated.items():
                identity = unit_id(dataset_id, seed)
                reference = load_contract(
                    reference_root / "splits" / f"{identity}.json",
                    PerturbHDSplitManifest,
                )
                recorded = reference_evidence.get(identity)
                if (
                    recorded is None
                    or recorded.manifest_digest != reference.digest
                    or recorded.member_count != len(reference.members)
                    or reference.evidence_source != "artifact-derived"
                    or members != reference.members
                ):
                    raise ValueError("owned split membership differs from the pinned reference")
                manifest = PerturbHDSplitManifest(
                    unit_id=identity,
                    dataset_id=dataset_id,
                    seed=seed,
                    evidence_source="official",
                    generator_revision="cell-gears==0.1.2",
                    environment_digest=environment_digest,
                    members=members,
                )
                write_json_atomic(staging / "splits" / f"{identity}.json", manifest)
                counts = _member_counts(members)
                evidence.append(
                    SplitManifestEvidence(
                        unit_id=identity,
                        manifest_digest=manifest.digest,
                        member_count=len(members),
                        train_count=counts["train"],
                        val_count=counts["val"],
                        test_count=counts["test"],
                        evidence_source="official",
                        reference_manifest_digest=reference.digest,
                        membership_match=True,
                    )
                )
                receipt_units.append(
                    PerturbHDSplitGenerationUnit(
                        unit_id=identity,
                        input_dataset_digest=observation.observed_sha256,
                        output_manifest_digest=manifest.digest,
                    )
                )
        repeated_source_report = verify_sources(cache_root, scope="split-generation")
        if repeated_source_report.digest != source_report.digest:
            raise RuntimeError("split-generation sources changed during the owned run")
        if _environment_digest() != environment_digest:
            raise RuntimeError("owned split runner environment changed during generation")
        receipt = PerturbHDSplitGenerationReceipt(
            status="passed",
            generator_revision="cell-gears==0.1.2",
            runner_revision=runner_revision,
            environment_digest=environment_digest,
            source_verification_report_digest=source_report.digest,
            reference_split_build_digest=reference_report.digest,
            units=tuple(receipt_units),
        )
        report = PerturbHDSplitBuildReport(
            status="passed",
            source_registry_digest=registry.digest,
            source_verification_report_digest=source_report.digest,
            reference_split_build_digest=reference_report.digest,
            split_generation_receipt_digest=receipt.digest,
            manifests=tuple(evidence),
        )
        write_json_atomic(staging / "reports" / "split-generation-receipt.json", receipt)
        write_json_atomic(staging / "reports" / "split-build.json", report)
        _publish_split_build(staging, output_root / "split-build")
        return report
    finally:
        _remove_tree(workspace)


def _runner_revision() -> str:
    package_root = Path(__file__).parent
    files = {
        "split_generation.py": Path(__file__),
        "source_and_splits.py": package_root / "source_and_splits.py",
        "contracts.py": package_root / "contracts.py",
        "conformance.py": package_root / "conformance.py",
        # Bind the executed SDK module, including when the legacy import is an alias.
        "data_preprocess/io.py": Path(
            importlib.import_module(commit_directory.__module__).__file__
        ),
    }
    digests: dict[str, str] = {}
    for name, path in files.items():
        payload = path.read_bytes()
        if name == "contracts.py":
            payload = re.sub(
                rb"^SPLIT_RUNNER_REVISION = .+$",
                b'SPLIT_RUNNER_REVISION = "<normalized>"',
                payload,
                count=1,
                flags=re.MULTILINE,
            )
        digests[name] = hashlib.sha256(payload).hexdigest()
    return canonical_digest(digests)


def _build_reference(
    archive_entry: PerturbHDSourceEntry,
    cache_root: Path,
    workspace: Path,
    registry_digest: str,
) -> tuple[Path, PerturbHDSplitBuildReport]:
    reference_output = workspace / "reference-output"
    reference_report = build_artifact_split_manifests(
        source_path(archive_entry, cache_root),
        reference_output,
    )
    reference_root = reference_output / "split-build"
    _validate_reference_report(reference_report, registry_digest)
    return reference_root, reference_report


def _environment_digest() -> str:
    observed_runtime = {
        "platform": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }
    expected_runtime = {
        key: SPLIT_ENVIRONMENT_IDENTITY[key] for key in ("platform", "machine", "python")
    }
    if observed_runtime != expected_runtime:
        raise RuntimeError("owned split runner environment does not match the reviewed identity")
    try:
        packages = tuple(
            (name, installed.version, _distribution_tree_digest(name))
            for name, _expected_version, _expected_digest in SPLIT_ENVIRONMENT_IDENTITY["packages"]
            for installed in (distribution(name),)
        )
    except PackageNotFoundError as exc:
        raise RuntimeError(
            "owned split runner environment does not match the reviewed identity"
        ) from exc
    observed = {**observed_runtime, "packages": packages}
    if observed != SPLIT_ENVIRONMENT_IDENTITY:
        raise RuntimeError("owned split runner environment does not match the reviewed identity")
    _verify_distribution_imports(name for name, _version, _digest in packages)
    digest = canonical_digest(observed)
    if digest != SPLIT_ENVIRONMENT_DIGEST:
        raise RuntimeError("owned split runner environment digest is inconsistent")
    return digest


def _verify_distribution_imports(names) -> None:
    for name in names:
        installed = distribution(name)
        allowed_files = {
            Path(installed.locate_file(item)).resolve()
            for item in installed.files or ()
            if Path(installed.locate_file(item)).is_file()
        }
        module = importlib.import_module(_IMPORT_BY_DISTRIBUTION[name])
        module_file = getattr(module, "__file__", None)
        if module_file is None or Path(module_file).resolve() not in allowed_files:
            raise RuntimeError("owned split runner imported code outside the reviewed environment")


def _distribution_tree_digest(name: str) -> str:
    installed = distribution(name)
    rows: list[tuple[str, int, str]] = []
    for item in sorted(installed.files or (), key=str):
        relative_path = str(item)
        if relative_path.endswith((".pyc", ".pyo")) or "/__pycache__/" in relative_path:
            continue
        path = Path(installed.locate_file(item))
        if not path.is_file():
            continue
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        rows.append((relative_path, path.stat().st_size, digest.hexdigest()))
    payload = json.dumps(rows, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def _load_gears_resources(
    gene2go_file: BinaryIO,
    essential_genes_file: BinaryIO,
) -> tuple[dict[str, object], tuple[str, ...]]:
    gene2go = _load_restricted_resource(gene2go_file, allow_numpy=False)
    essential_genes = _load_restricted_resource(essential_genes_file, allow_numpy=True)
    if not isinstance(gene2go, dict) or any(not isinstance(key, str) for key in gene2go):
        raise ValueError("GEARS gene2go resource has an unsupported shape")
    try:
        genes = tuple(str(gene) for gene in essential_genes)
    except TypeError as exc:
        raise ValueError("GEARS essential-gene resource has an unsupported shape") from exc
    if not genes or any(not gene for gene in genes):
        raise ValueError("GEARS essential-gene resource is empty or malformed")
    return gene2go, genes


def _generate_dataset_memberships(
    raw_file: BinaryIO,
    gene2go: dict[str, object],
    essential_genes: tuple[str, ...],
) -> dict[int, tuple[SplitMember, ...]]:
    try:
        import anndata
        import numpy as np
        import scanpy as sc
        from gears.data_utils import DataSplitter
        from gears.utils import filter_pert_in_go
    except ImportError as exc:
        raise RuntimeError(
            "owned split generation requires the reviewed cell-gears environment"
        ) from exc

    adata = anndata.read_h5ad(raw_file)
    sc.pp.filter_cells(adata, min_counts=1000)
    sc.pp.filter_cells(adata, min_genes=500)
    sc.pp.filter_genes(adata, min_cells=5)
    counts = adata.obs["gene"].value_counts()
    adata = adata[adata.obs["gene"].isin(counts[counts >= 20].index)].copy()
    adata.obs["condition"] = adata.obs["gene"].apply(
        lambda gene: f"{gene}+ctrl" if gene != "non-targeting" else "ctrl"
    )
    perturbation_names = np.unique([gene for gene in essential_genes if gene in gene2go])
    mask = adata.obs["condition"].apply(
        lambda condition: filter_pert_in_go(condition, perturbation_names)
    )
    adata = adata[adata.obs.index[mask]].copy()
    generated: dict[int, tuple[SplitMember, ...]] = {}
    for seed in (1, 2, 3):
        split_adata, _subgroup = DataSplitter(adata, split_type="simulation").split_data(
            train_gene_set_size=0.75,
            combo_seen2_train_frac=0.75,
            seed=seed,
        )
        members: list[SplitMember] = []
        for split in ("train", "val", "test"):
            conditions = split_adata.obs.loc[split_adata.obs["split"] == split, "condition"]
            for condition in sorted(set(str(value) for value in conditions)):
                perturbation = condition.replace("+ctrl", "").replace("ctrl+", "")
                if perturbation not in {"ctrl", "non-targeting"}:
                    members.append(SplitMember(perturbation=perturbation, split=split))
        generated[seed] = tuple(sorted(members, key=lambda item: item.perturbation))
    return generated


@contextmanager
def _verified_source_snapshot(
    entry: PerturbHDSourceEntry,
    cache_root: Path,
    snapshot_root: Path,
):
    if entry.expected_size is None or entry.sha256 is None:
        raise ValueError("owned split source lacks a reviewed content pin")
    source = source_path(entry, cache_root)
    before = os.lstat(source)
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise ValueError("owned split source is not a regular file")
    descriptor = os.open(
        source,
        os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0),
    )
    snapshot_directory = snapshot_root / entry.source_id
    snapshot_directory.mkdir(parents=True, mode=0o700)
    snapshot = snapshot_directory / entry.filename
    snapshot_descriptor = os.open(
        snapshot,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    read_descriptor = -1
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise RuntimeError("owned split source changed while opening")
        digest = hashlib.sha256()
        copied = 0
        while chunk := os.read(descriptor, 1024 * 1024):
            digest.update(chunk)
            copied += len(chunk)
            _write_all(snapshot_descriptor, chunk)
        after = os.fstat(descriptor)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
        ):
            raise RuntimeError("owned split source changed while snapshotting")
        if copied != entry.expected_size or f"sha256:{digest.hexdigest()}" != entry.sha256:
            raise ValueError("owned split source digest does not match its pin")
        os.fsync(snapshot_descriptor)
        os.close(snapshot_descriptor)
        snapshot_descriptor = -1
        snapshot.chmod(0o400)
        read_descriptor = os.open(
            snapshot,
            os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0),
        )
        snapshot_metadata = os.fstat(read_descriptor)
        if not stat.S_ISREG(snapshot_metadata.st_mode):
            raise RuntimeError("owned split snapshot is not a regular file")
        if _descriptor_digest(read_descriptor) != entry.sha256:
            raise RuntimeError("owned split snapshot does not match its source pin")
        snapshot.unlink()
        with os.fdopen(os.dup(read_descriptor), "rb") as snapshot_file:
            yield snapshot_file
        if _descriptor_digest(read_descriptor) != entry.sha256:
            raise RuntimeError("owned split snapshot changed during generation")
    finally:
        if read_descriptor >= 0:
            os.close(read_descriptor)
        if snapshot_descriptor >= 0:
            os.close(snapshot_descriptor)
        os.close(descriptor)
        snapshot.unlink(missing_ok=True)


def _write_all(descriptor: int, payload: bytes) -> None:
    view = memoryview(payload)
    while view:
        written = os.write(descriptor, view)
        view = view[written:]


def _descriptor_digest(descriptor: int) -> str:
    digest = hashlib.sha256()
    offset = 0
    while chunk := os.pread(descriptor, 1024 * 1024, offset):
        digest.update(chunk)
        offset += len(chunk)
    return f"sha256:{digest.hexdigest()}"


class _ResourceUnpickler(pickle.Unpickler):
    _NUMPY_GLOBALS = {
        ("numpy", "dtype"),
        ("numpy", "ndarray"),
        ("numpy.core.multiarray", "_reconstruct"),
    }

    def __init__(self, stream: io.BytesIO, *, allow_numpy: bool) -> None:
        super().__init__(stream)
        self._allow_numpy = allow_numpy

    def find_class(self, module: str, name: str) -> object:
        if self._allow_numpy and (module, name) in self._NUMPY_GLOBALS:
            import numpy as np

            return {
                ("numpy", "dtype"): np.dtype,
                ("numpy", "ndarray"): np.ndarray,
                ("numpy.core.multiarray", "_reconstruct"): np.core.multiarray._reconstruct,
            }[(module, name)]
        raise pickle.UnpicklingError("GEARS resource pickle contains an unsupported global")


def _load_restricted_resource(source: Path | BinaryIO, *, allow_numpy: bool) -> object:
    if isinstance(source, Path):
        with source.open("rb") as handle:
            payload = handle.read(_MAX_RESOURCE_BYTES + 1)
    else:
        payload = source.read(_MAX_RESOURCE_BYTES + 1)
    if len(payload) > _MAX_RESOURCE_BYTES:
        raise ValueError("GEARS resource exceeds the input limit")
    stream = io.BytesIO(payload)
    value = _ResourceUnpickler(stream, allow_numpy=allow_numpy).load()
    if stream.tell() != len(payload):
        raise ValueError("GEARS resource pickle contains trailing bytes")
    return value


def _validate_reference_report(report: PerturbHDSplitBuildReport, registry_digest: str) -> None:
    if (
        report.status != "inconclusive"
        or len(report.manifests) != 12
        or {item.evidence_source for item in report.manifests} != {"artifact-derived"}
        or report.analysis_archive_digest != ANALYSIS_ARCHIVE_DIGEST
        or report.source_registry_digest != registry_digest
    ):
        raise ValueError("owned split generation requires the pinned reference split build")


def _member_counts(members: tuple[SplitMember, ...]) -> dict[str, int]:
    counts = {name: 0 for name in ("train", "val", "test")}
    for member in members:
        counts[member.split] += 1
    return counts


def _publish_split_build(staging: Path, destination: Path) -> None:
    try:
        metadata = os.lstat(destination)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("split-build destination must be a real directory")
    commit_directory(staging, destination, replace=True)


def _remove_tree(path: Path) -> None:
    import shutil

    if path.exists():
        shutil.rmtree(path)


__all__ = ["generate_owned_split_manifests"]
