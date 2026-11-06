from __future__ import annotations

import hashlib
import os
import pickle
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from alphadiana.data_preprocess.bio.perturbhd import (
    ANALYSIS_ARCHIVE_DIGEST,
    DATASET_IDS,
    SPLIT_ENVIRONMENT_DIGEST,
    SPLIT_ENVIRONMENT_IDENTITY,
    SPLIT_GENERATION_SOURCE_IDS,
    SPLIT_RUNNER_REVISION,
    PerturbHDSourceEntry,
    PerturbHDSourceVerificationReport,
    PerturbHDSplitBuildReport,
    PerturbHDSplitGenerationReceipt,
    PerturbHDSplitManifest,
    SourcePolicy,
    SourceVerificationEntry,
    SplitManifestEvidence,
    SplitMember,
    generate_owned_split_manifests,
    load_source_registry,
    unit_id,
)
from alphacore_cli.evaluation.bio_perturbhd import main as perturbhd_main
from alphadiana.data_preprocess.bio.perturbhd.source_and_splits import (
    validate_owned_split_reference,
    write_json_atomic,
)
from alphadiana.data_preprocess.bio.perturbhd.split_generation import (
    _environment_digest,
    _load_restricted_resource,
    _runner_revision,
    _verified_source_snapshot,
    _verify_distribution_imports,
)


def test_owned_runner_publishes_twelve_receipt_bound_official_splits(tmp_path: Path) -> None:
    registry = load_source_registry()
    source_report = _passed_split_source_report(registry)
    reference = _reference_split_build(tmp_path, registry.digest)
    members = _members()

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.load_source_registry",
            return_value=registry,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.verify_sources",
            side_effect=(source_report, source_report),
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._build_reference",
            return_value=(reference, _load_reference_report(reference)),
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._runner_revision",
            return_value=SPLIT_RUNNER_REVISION,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._environment_digest",
            return_value=SPLIT_ENVIRONMENT_DIGEST,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._load_gears_resources",
            return_value=({}, ()),
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._verified_source_snapshot",
            side_effect=_snapshot,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._generate_dataset_memberships",
            return_value={seed: members for seed in (1, 2, 3)},
        ),
    ):
        report = generate_owned_split_manifests(
            tmp_path / "cache",
            tmp_path / "output",
        )

    assert report.status == "passed"
    assert len(report.manifests) == 12
    assert {item.evidence_source for item in report.manifests} == {"official"}
    bundle = tmp_path / "output" / "split-build"
    receipt = PerturbHDSplitGenerationReceipt.model_validate_json(
        (bundle / "reports" / "split-generation-receipt.json").read_bytes()
    )
    assert receipt.runner_revision == SPLIT_RUNNER_REVISION
    assert receipt.environment_digest == SPLIT_ENVIRONMENT_DIGEST
    assert receipt.source_verification_report_digest == source_report.digest
    assert report.split_generation_receipt_digest == receipt.digest
    assert len(receipt.units) == 12
    manifests = tuple((bundle / "splits").glob("*.json"))
    assert len(manifests) == 12
    for path in manifests:
        manifest = PerturbHDSplitManifest.model_validate_json(path.read_bytes())
        assert manifest.evidence_source == "official"
        assert manifest.generator_revision == "cell-gears==0.1.2"
    validate_owned_split_reference(bundle, report, receipt)
    next((bundle / "reference" / "splits").glob("*.json")).unlink()
    with pytest.raises(FileNotFoundError):
        validate_owned_split_reference(bundle, report, receipt)


def test_owned_runner_rejects_modified_runner_bytes(tmp_path: Path) -> None:
    registry = load_source_registry()
    source_report = _passed_split_source_report(registry)

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.load_source_registry",
            return_value=registry,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.verify_sources",
            return_value=source_report,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation._runner_revision",
            return_value=f"sha256:{'f' * 64}",
        ),
        pytest.raises(RuntimeError, match="runner bytes"),
    ):
        generate_owned_split_manifests(
            tmp_path / "cache",
            tmp_path / "output",
        )

    assert not (tmp_path / "output" / "split-build").exists()


def test_owned_runner_revision_matches_packaged_code_bundle() -> None:
    assert _runner_revision() == SPLIT_RUNNER_REVISION


def test_owned_runner_binds_executed_sdk_bytes(monkeypatch, tmp_path: Path) -> None:
    from alphadiana.data_preprocess import io as sdk

    altered = tmp_path / "io.py"
    altered.write_bytes(Path(sdk.__file__).read_bytes() + b"\n# changed SDK\n")
    monkeypatch.setattr(sdk, "__file__", str(altered))
    assert _runner_revision() != SPLIT_RUNNER_REVISION


def test_owned_runner_keeps_unverified_sources_inconclusive(tmp_path: Path) -> None:
    registry = load_source_registry()
    source_report = PerturbHDSourceVerificationReport(
        scope="split-generation",
        status="inconclusive",
        source_registry_digest=registry.digest,
        entries=tuple(
            SourceVerificationEntry(
                source_id=source_id,
                status="missing",
                license_id=next(
                    entry.license_id for entry in registry.entries if entry.source_id == source_id
                ),
                reason_code="file_missing",
            )
            for source_id in SPLIT_GENERATION_SOURCE_IDS
        ),
    )
    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.load_source_registry",
            return_value=registry,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.verify_sources",
            return_value=source_report,
        ),
    ):
        report = generate_owned_split_manifests(
            tmp_path / "cache",
            tmp_path / "output",
        )

    assert report.status == "inconclusive"
    assert not report.manifests
    bundle = tmp_path / "output" / "split-build"
    assert not (bundle / "splits").exists()
    assert not (bundle / "reports" / "split-generation-receipt.json").exists()


def test_owned_split_cli_has_no_provenance_override(tmp_path: Path) -> None:
    report = SimpleNamespace(status="passed", manifests=tuple(range(12)))
    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.split_generation.generate_owned_split_manifests",
        return_value=report,
    ) as generate:
        exit_code = perturbhd_main(
            [
                "build",
                "owned-splits",
                "--cache-root",
                str(tmp_path / "cache"),
                "--output-root",
                str(tmp_path / "output"),
            ]
        )

    assert exit_code == 0
    generate.assert_called_once_with(
        tmp_path / "cache",
        tmp_path / "output",
    )
    with pytest.raises(SystemExit):
        perturbhd_main(
            [
                "build",
                "owned-splits",
                "--cache-root",
                str(tmp_path / "cache"),
                "--output-root",
                str(tmp_path / "output"),
                "--runner-revision",
                f"sha256:{'f' * 64}",
            ]
        )


def test_owned_runner_rejects_unreviewed_environment() -> None:
    with (
        patch("platform.system", return_value="Linux"),
        patch("platform.machine", return_value="x86_64"),
        patch("platform.python_version", return_value="3.10.13"),
        pytest.raises(RuntimeError, match="reviewed identity"),
    ):
        _environment_digest()


def test_owned_runner_rejects_wrong_package_version_without_tree_scan() -> None:
    versions = dict(SPLIT_ENVIRONMENT_IDENTITY["packages"])
    with (
        patch("platform.system", return_value="Linux"),
        patch("platform.machine", return_value="x86_64"),
        patch("platform.python_version", return_value="3.10.12"),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.distribution",
            side_effect=lambda name: SimpleNamespace(version=versions[name] + ".changed"),
        ),
        pytest.raises(RuntimeError, match="reviewed identity"),
    ):
        _environment_digest()


def test_owned_environment_uses_versions_and_module_origins_without_metadata_hashes(tmp_path):
    versions = dict(SPLIT_ENVIRONMENT_IDENTITY["packages"])
    module = tmp_path / "qualified" / "__init__.py"
    module.parent.mkdir()
    module.write_text("# selected package")

    class Installed:
        def __init__(self, name):
            self.version = versions[name]

        @property
        def files(self):
            pytest.fail("environment admission must not enumerate installed trees")

        def locate_file(self, item):
            return module.parent

    with (
        patch("platform.system", return_value="Linux"),
        patch("platform.machine", return_value="x86_64"),
        patch("platform.python_version", return_value="3.10.12"),
        patch("alphadiana.data_preprocess.bio.perturbhd.split_generation.distribution", side_effect=Installed),
        patch("alphadiana.data_preprocess.bio.perturbhd.split_generation.importlib.import_module", return_value=SimpleNamespace(__file__=str(module))),
    ):
        assert _environment_digest() == SPLIT_ENVIRONMENT_DIGEST
        (module.parent / "INSTALLER").write_text("different installer metadata")
        assert _environment_digest() == SPLIT_ENVIRONMENT_DIGEST


def test_owned_runner_rejects_shadow_imported_distribution(tmp_path: Path) -> None:
    reviewed = tmp_path / "reviewed" / "numpy" / "__init__.py"
    reviewed.parent.mkdir(parents=True)
    reviewed.write_text("", encoding="utf-8")
    shadow = tmp_path / "shadow" / "numpy" / "__init__.py"
    shadow.parent.mkdir(parents=True)
    shadow.write_text("", encoding="utf-8")
    installed = SimpleNamespace(
        files=(Path("numpy/__init__.py"),),
        locate_file=lambda item: tmp_path / "reviewed" / item,
    )
    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.distribution",
            return_value=installed,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.split_generation.importlib.import_module",
            return_value=SimpleNamespace(__file__=str(shadow)),
        ),
        pytest.raises(RuntimeError, match="outside the reviewed environment"),
    ):
        _verify_distribution_imports(("numpy",))


def test_gears_resource_loader_rejects_unapproved_pickle_globals(tmp_path: Path) -> None:
    resource = tmp_path / "resource.pkl"
    resource.write_bytes(pickle.dumps(os.system))

    with pytest.raises(pickle.UnpicklingError, match="unsupported global"):
        _load_restricted_resource(resource, allow_numpy=True)


def test_owned_runner_consumes_an_isolated_verified_snapshot(tmp_path: Path) -> None:
    payload = b"reviewed split input"
    source = tmp_path / "cache" / "downloads" / "test-source" / "input.bin"
    source.parent.mkdir(parents=True)
    source.write_bytes(payload)
    entry = PerturbHDSourceEntry(
        source_id="test-source",
        role="split-resource",
        uri="https://dataverse.harvard.edu/api/access/datafile/1",
        filename="input.bin",
        expected_size=len(payload),
        sha256="sha256:" + hashlib.sha256(payload).hexdigest(),
        identity_status="verified",
        license_id="CC0-1.0",
        license_status="known",
        policy=SourcePolicy(ci_download=False, cache=True, redistribute=True, user_supplied=False),
    )

    with _verified_source_snapshot(entry, tmp_path / "cache", tmp_path / "snapshots") as snap:
        assert os.fstat(snap.fileno()).st_ino != source.stat().st_ino
        assert not tuple((tmp_path / "snapshots").rglob("input.bin"))
        replacement = source.with_suffix(".replacement")
        replacement.write_bytes(b"changed source bytes")
        replacement.replace(source)
        assert snap.read() == payload

    assert snap.closed


def _passed_split_source_report(registry) -> PerturbHDSourceVerificationReport:
    entries = {entry.source_id: entry for entry in registry.entries}
    return PerturbHDSourceVerificationReport(
        scope="split-generation",
        status="passed",
        source_registry_digest=registry.digest,
        entries=tuple(
            SourceVerificationEntry(
                source_id=source_id,
                status="verified",
                observed_size=entries[source_id].expected_size,
                observed_sha256=entries[source_id].sha256,
                license_id=entries[source_id].license_id,
            )
            for source_id in SPLIT_GENERATION_SOURCE_IDS
        ),
    )


@contextmanager
def _snapshot(*_args):
    yield Path("snapshot")


def _reference_split_build(tmp_path: Path, registry_digest: str) -> Path:
    root = tmp_path / "reference" / "split-build"
    evidence = []
    for dataset_id in DATASET_IDS:
        for seed in (1, 2, 3):
            identity = unit_id(dataset_id, seed)
            manifest = PerturbHDSplitManifest(
                unit_id=identity,
                dataset_id=dataset_id,
                seed=seed,
                evidence_source="artifact-derived",
                generator_revision="reference-test",
                environment_digest=f"sha256:{'a' * 64}",
                members=_members(),
            )
            write_json_atomic(root / "splits" / f"{identity}.json", manifest)
            evidence.append(
                SplitManifestEvidence(
                    unit_id=identity,
                    manifest_digest=manifest.digest,
                    member_count=3,
                    train_count=1,
                    val_count=1,
                    test_count=1,
                    evidence_source="artifact-derived",
                )
            )
    report = PerturbHDSplitBuildReport(
        status="inconclusive",
        source_registry_digest=registry_digest,
        analysis_archive_digest=ANALYSIS_ARCHIVE_DIGEST,
        manifests=tuple(evidence),
    )
    write_json_atomic(root / "reports" / "split-build.json", report)
    return root


def _load_reference_report(root: Path) -> PerturbHDSplitBuildReport:
    return PerturbHDSplitBuildReport.model_validate_json(
        (root / "reports" / "split-build.json").read_bytes()
    )


def _members() -> tuple[SplitMember, ...]:
    return (
        SplitMember(perturbation="A", split="train"),
        SplitMember(perturbation="B", split="val"),
        SplitMember(perturbation="C", split="test"),
    )
