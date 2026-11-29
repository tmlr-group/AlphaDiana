from __future__ import annotations

import hashlib
import io
import json
import os
import pickle
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from alphadiana.data_preprocess.bio.perturbhd import (
    ANALYSIS_ARCHIVE_DIGEST,
    DATASET_IDS,
    GATE_B_SOURCE_IDS,
    SPLIT_GENERATION_SOURCE_IDS,
    PerturbHDSourceVerificationReport,
    PerturbHDSplitManifest,
    SourceVerificationEntry,
    acquire_source,
    build_artifact_split_manifests,
    build_imported_split_manifests,
    load_source_registry,
    verify_sources,
)
from alphadiana.data_preprocess.bio.perturbhd.source_and_splits import (
    _MAX_SPLIT_PICKLE_BYTES,
    _observe_file_at,
    _observe_revision,
    _read_official_split_pickle,
    _read_split_frame,
    _require_allowed_download_url,
    _run_git_at,
    _split_manifest,
    gate_b_verification_failure,
    representative_verification_failure,
    write_json_atomic,
)


def test_source_registry_separates_verified_identity_from_license_status() -> None:
    registry = load_source_registry()
    entries = {entry.source_id: entry for entry in registry.entries}

    assert len(entries) == 11
    assert entries["analysis-data"].expected_size == 130_762_332
    assert entries["analysis-data"].identity_status == "verified"
    assert entries["analysis-data"].license_id == "CC-BY-4.0"
    assert entries["analysis-data"].license_status == "known"
    assert entries["replogle-k562-gw"].expected_size == 65_830_941_948
    assert entries["replogle-k562-gw"].identity_status == "verified"
    assert entries["replogle-k562-gw"].source_id not in DATASET_IDS
    hallmark = entries["msigdb-h-all-2023-1-hs"]
    assert hallmark.expected_size == 48_649
    assert hallmark.sha256 == (
        "sha256:27e48f776cda235ad5b63acaecc3136853ee79c6447d883ce2b070a4d2d47b75"
    )
    assert hallmark.identity_status == "verified"
    assert hallmark.license_id == "CC-BY-4.0"
    assert entries["gears-gene2go"].sha256 == (
        "sha256:f145c5e84a53048d87942a417d870a4f2d8db50200b96e492b358c13aba8c771"
    )
    assert entries["gears-gene2go"].license_id == "CC0-1.0"
    assert entries["gears-essential-pert-genes"].sha256 == (
        "sha256:46c3dfe354d8ad5c0da22c69f3d0ca451987b1a61ed9d984279b22b9565ff8d7"
    )
    assert entries["gears-essential-pert-genes"].license_id == "CC0-1.0"


def test_split_generation_scope_contains_only_owned_runner_inputs(tmp_path: Path) -> None:
    registry = load_source_registry()
    entries = {entry.source_id: entry for entry in registry.entries}
    for source_id in SPLIT_GENERATION_SOURCE_IDS:
        entry = entries[source_id]
        path = tmp_path / "downloads" / source_id / entry.filename
        path.parent.mkdir(parents=True)
        path.write_bytes(source_id.encode())

    report = verify_sources(tmp_path, scope="split-generation")

    assert {entry.source_id for entry in report.entries} == set(SPLIT_GENERATION_SOURCE_IDS)
    assert "perturb-hd-repository" not in {entry.source_id for entry in report.entries}


@pytest.mark.parametrize(
    ("source_id", "expected_digest"),
    [
        (
            "analysis-data-gene",
            "sha256:eebbbf584899a7329b13750b781fcee925c81939bac4d030a0a38a61bde5789e",
        ),
        (
            "replogle-k562-essential",
            "sha256:3e5a63a9e892b21029bb55fca4e12517a49aad7af6c14133ca63d12cf68c6cee",
        ),
        (
            "replogle-rpe1-essential",
            "sha256:9b05ef1f81526216fa008d677e9e0d03dce9a2f7a95499a4fb81e505e9d88ef1",
        ),
        (
            "replogle-k562-gw",
            "sha256:b697ef7fedcec2972ec334608f86f2a29cb25e70c81b6725195f4cda60a9de2c",
        ),
        (
            "nadig-hepg2",
            "sha256:e1ad7c3c5a201c861a207a858aa7e59f5e6ac1955674c415f7de0d1dadadb52e",
        ),
        (
            "nadig-jurkat",
            "sha256:ffbe15f2c8f7ffcfd7b0ba9e6937d4ebc2d03b0179fa8234648a59bcb82c04a3",
        ),
    ],
)
def test_source_registry_pins_observed_raw_bytes(
    source_id: str,
    expected_digest: str,
) -> None:
    source = next(entry for entry in load_source_registry().entries if entry.source_id == source_id)

    assert source.identity_status == "verified"
    assert source.sha256 == expected_digest


def test_source_registry_rejects_duplicate_json_keys() -> None:
    payload = files("alphadiana.data_preprocess.bio.perturbhd").joinpath(
        "source_registry_v1.json"
    ).read_bytes()
    duplicated = payload.replace(
        b'"schema_version": 1,',
        b'"schema_version": 1, "schema_version": 1,',
        1,
    )
    resource = SimpleNamespace(
        joinpath=lambda _name: SimpleNamespace(read_bytes=lambda: duplicated)
    )

    with (
        patch("importlib.resources.files", return_value=resource),
        pytest.raises(ValueError, match="duplicate key 'schema_version'"),
    ):
        load_source_registry()


@pytest.mark.parametrize("license_id", [None, "unknown", "NOASSERTION", "n/a", "tbd"])
def test_source_registry_requires_a_reviewed_identifier_for_known_licenses(
    license_id: str | None,
) -> None:
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    source = next(entry for entry in payload["entries"] if entry["source_id"] == "analysis-data")
    source["license_status"] = "known"
    source["license_id"] = license_id
    payload["entries"] = tuple(payload["entries"])

    with pytest.raises(ValueError, match="license identifier"):
        type(registry).model_validate(payload)


def test_acquisition_refuses_sources_without_reviewed_content_pins(tmp_path: Path) -> None:
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    source = next(entry for entry in payload["entries"] if entry["source_id"] == "analysis-data")
    source["identity_status"] = "unverified"
    source["sha256"] = None
    payload["entries"] = tuple(payload["entries"])
    patched_registry = type(registry).model_validate(payload)

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
            return_value=patched_registry,
        ),
        pytest.raises(ValueError, match="no reviewed content pin"),
    ):
        acquire_source("analysis-data", tmp_path)


def test_acquisition_refuses_automatic_download_for_user_supplied_sources(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="cannot be acquired automatically under its policy"):
        acquire_source("replogle-k562-essential", tmp_path)


def test_acquisition_rejects_unapproved_initial_host_before_network(tmp_path: Path) -> None:
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    source = next(entry for entry in payload["entries"] if entry["source_id"] == "analysis-data")
    source["uri"] = "https://unapproved.example/analysis_data.zip"
    source["license_id"] = "test-license"
    source["license_status"] = "known"
    patched_registry = type(registry).model_validate_json(json.dumps(payload))

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
            return_value=patched_registry,
        ),
        patch("urllib.request.build_opener") as opener,
        pytest.raises(ValueError, match="approved HTTPS hosts"),
    ):
        acquire_source("analysis-data", tmp_path)

    opener.assert_not_called()


def test_acquisition_allows_the_pinned_broad_msigdb_host() -> None:
    hallmark = next(
        entry
        for entry in load_source_registry().entries
        if entry.source_id == "msigdb-h-all-2023-1-hs"
    )

    _require_allowed_download_url(hallmark.uri)


def test_acquisition_allows_only_figshare_cloudflare_storage() -> None:
    host = "44c1cec316ec56bca76dfd65d2882b20.r2.cloudflarestorage.com"
    _require_allowed_download_url(f"https://{host}/figshare-com-storage/64170961/analysis_data.zip")

    for url in (
        "https://different-account.r2.cloudflarestorage.com/figshare-com-storage/file",
        f"https://{host}/different-bucket/file",
        f"http://{host}/figshare-com-storage/file",
    ):
        with pytest.raises(ValueError, match="approved HTTPS hosts"):
            _require_allowed_download_url(url)


def test_acquisition_rejects_a_download_replaced_before_publication(tmp_path: Path) -> None:
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    source = next(entry for entry in payload["entries"] if entry["source_id"] == "analysis-data")
    expected = b"good"
    source["expected_size"] = len(expected)
    source["sha256"] = f"sha256:{hashlib.sha256(expected).hexdigest()}"
    source["license_id"] = "test-license"
    source["license_status"] = "known"
    payload["entries"] = tuple(payload["entries"])
    patched_registry = type(registry).model_validate(payload)

    class Response(io.BytesIO):
        headers = {"Content-Length": str(len(expected))}

        def geturl(self) -> str:
            return source["uri"]

    real_replace = os.replace

    def replace_swapped(
        source_name: str,
        destination_name: str,
        *,
        src_dir_fd: int,
        dst_dir_fd: int,
    ) -> None:
        os.unlink(source_name, dir_fd=src_dir_fd)
        descriptor = os.open(
            source_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
            dir_fd=src_dir_fd,
        )
        try:
            os.write(descriptor, b"evil")
        finally:
            os.close(descriptor)
        real_replace(
            source_name,
            destination_name,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
        )

    opener = SimpleNamespace(open=lambda *_args, **_kwargs: Response(expected))
    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
            return_value=patched_registry,
        ),
        patch("urllib.request.build_opener", return_value=opener),
        patch("os.replace", side_effect=replace_swapped),
        pytest.raises(RuntimeError, match="changed during publication"),
    ):
        acquire_source("analysis-data", tmp_path)

    assert (tmp_path / "downloads" / "analysis-data" / source["filename"]).read_bytes() == b"evil"


def test_concurrent_acquisition_downloads_and_publishes_once(tmp_path: Path) -> None:
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    source = next(entry for entry in payload["entries"] if entry["source_id"] == "analysis-data")
    expected = b"reviewed"
    source["expected_size"] = len(expected)
    source["sha256"] = f"sha256:{hashlib.sha256(expected).hexdigest()}"
    source["license_id"] = "test-license"
    source["license_status"] = "known"
    payload["entries"] = tuple(payload["entries"])
    patched_registry = type(registry).model_validate(payload)
    calls = 0
    calls_lock = threading.Lock()

    class Response(io.BytesIO):
        headers = {"Content-Length": str(len(expected))}

        def geturl(self) -> str:
            return source["uri"]

    class Opener:
        def open(self, *_args: object, **_kwargs: object) -> Response:
            nonlocal calls
            with calls_lock:
                calls += 1
            return Response(expected)

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
            return_value=patched_registry,
        ),
        patch("urllib.request.build_opener", return_value=Opener()),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        results = tuple(pool.map(lambda _: acquire_source("analysis-data", tmp_path), range(2)))

    assert results[0] == results[1]
    assert results[0].read_bytes() == expected
    assert calls == 1


def test_source_verification_is_inconclusive_when_required_files_or_licenses_are_missing(
    tmp_path: Path,
) -> None:
    report = verify_sources(tmp_path, scope="gate-b")

    assert report.status == "inconclusive"
    assert {entry.status for entry in report.entries} == {"missing"}
    code = next(entry for entry in report.entries if entry.source_id == "perturb-hd-repository")
    assert code.status == "missing"
    assert code.observed_revision is None
    assert code.reason_code == "checkout_missing"


def test_source_verification_classifies_a_dirty_checkout_as_mismatch(tmp_path: Path) -> None:
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    code = next(
        entry for entry in payload["entries"] if entry["source_id"] == "perturb-hd-repository"
    )
    checkout = tmp_path / "checkouts" / code["checkout_path"]
    code["revision"] = _initialize_git_repository(checkout)
    code["license_id"] = "test-license"
    code["license_status"] = "known"
    (checkout / "untracked.py").write_text("pass\n", encoding="utf-8")
    patched_registry = type(registry).model_validate_json(json.dumps(payload))

    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
        return_value=patched_registry,
    ):
        report = verify_sources(tmp_path, scope="gate-a")

    observed = next(entry for entry in report.entries if entry.source_id == "perturb-hd-repository")
    assert observed.status == "mismatch"
    assert observed.reason_code == "checkout_invalid"


@pytest.mark.parametrize(
    "failure",
    (RuntimeError("checkout raced"), subprocess.TimeoutExpired(["git"], 30)),
)
def test_source_verification_classifies_git_observation_failures(
    tmp_path: Path,
    failure: BaseException,
) -> None:
    registry = load_source_registry()
    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits._observe_revision",
            side_effect=failure,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
            return_value=registry,
        ),
    ):
        report = verify_sources(tmp_path, scope="gate-a")

    code = next(entry for entry in report.entries if entry.source_id == "perturb-hd-repository")
    assert report.status == "failed"
    assert code.status == "mismatch"
    assert code.reason_code == "checkout_invalid"


def test_gate_b_source_validator_rejects_wrong_scope(tmp_path: Path) -> None:
    registry = load_source_registry()
    report = verify_sources(tmp_path, scope="gate-a")

    assert gate_b_verification_failure(registry, report) == (
        "source verification scope does not cover Gate B"
    )


def test_representative_source_validator_rejects_wrong_scope_and_bytes() -> None:
    registry = _reviewed_test_registry()
    gate_b = PerturbHDSourceVerificationReport(
        scope="gate-b",
        status="passed",
        source_registry_digest=registry.digest,
        entries=tuple(
            _verified_source_evidence(registry, source_id) for source_id in GATE_B_SOURCE_IDS
        ),
    )
    assert representative_verification_failure(registry, gate_b) == (
        "source verification scope does not cover representative Gate B"
    )

    source_ids = ("perturb-hd-repository", "nadig-hepg2", "msigdb-h-all-2023-1-hs")
    evidence = list(_verified_source_evidence(registry, source_id) for source_id in source_ids)
    evidence[1] = evidence[1].model_copy(update={"observed_sha256": f"sha256:{'f' * 64}"})
    representative = PerturbHDSourceVerificationReport(
        scope="representative",
        status="passed",
        source_registry_digest=registry.digest,
        entries=tuple(evidence),
    )
    assert representative_verification_failure(registry, representative) == (
        "source verification bytes do not match nadig-hepg2"
    )


def test_source_verification_rejects_symlinked_cache_parent(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "downloads").symlink_to(outside, target_is_directory=True)

    report = verify_sources(tmp_path, scope="gate-a")

    assert report.status == "failed"
    analysis = next(entry for entry in report.entries if entry.source_id == "analysis-data")
    assert analysis.status == "mismatch"
    assert analysis.reason_code == "unsafe_cache_path"


@pytest.mark.parametrize("leaf_kind", ["symlink", "fifo"])
def test_source_verification_rejects_unsafe_cache_leaf(
    tmp_path: Path,
    leaf_kind: str,
) -> None:
    source = tmp_path / "downloads" / "analysis-data"
    source.mkdir(parents=True)
    leaf = source / "analysis_data.zip"
    if leaf_kind == "symlink":
        target = tmp_path / "target"
        target.write_bytes(b"not the archive")
        leaf.symlink_to(target)
    else:
        os.mkfifo(leaf)

    report = verify_sources(tmp_path, scope="gate-a")

    assert report.status == "failed"
    analysis = next(entry for entry in report.entries if entry.source_id == "analysis-data")
    assert analysis.status == "mismatch"
    assert analysis.reason_code == "unsafe_cache_path"


def test_cached_source_rejects_metadata_change_after_hashing(tmp_path: Path) -> None:
    directory = os.open(tmp_path, os.O_RDONLY)
    (tmp_path / "source.bin").write_bytes(b"source")
    real_fstat = os.fstat
    calls = 0

    def changed_after_read(descriptor: int):
        nonlocal calls
        observed = real_fstat(descriptor)
        calls += 1
        if calls == 2:
            values = list(observed)
            values[8] += 1
            return os.stat_result(values)
        return observed

    try:
        with (
            patch("os.fstat", side_effect=changed_after_read),
            pytest.raises(RuntimeError, match="changed while reading"),
        ):
            _observe_file_at(directory, "source.bin")
    finally:
        os.close(directory)


def test_revision_source_requires_exact_clean_checkout_root(tmp_path: Path) -> None:
    registry = load_source_registry()
    entry = next(item for item in registry.entries if item.source_id == "perturb-hd-repository")
    checkout = tmp_path / "checkouts" / entry.checkout_path
    revision = _initialize_git_repository(checkout)

    assert _observe_revision(entry, tmp_path) == revision

    (checkout / "untracked.py").write_text("pass\n", encoding="utf-8")
    with pytest.raises(ValueError, match="tracked modifications"):
        _observe_revision(entry, tmp_path)


def test_revision_source_rejects_head_change_during_verification(tmp_path: Path) -> None:
    registry = load_source_registry()
    entry = next(item for item in registry.entries if item.source_id == "perturb-hd-repository")
    checkout = tmp_path / "checkouts" / entry.checkout_path
    _initialize_git_repository(checkout)
    real_run = subprocess.run
    head_reads = 0

    def changing_head(*args: object, **kwargs: object):
        nonlocal head_reads
        command = args[0]
        if isinstance(command, list) and command[-2:] == ["rev-parse", "HEAD"]:
            head_reads += 1
            if head_reads == 2:
                return subprocess.CompletedProcess(command, 0, stdout=f"{'f' * 40}\n", stderr="")
        return real_run(*args, **kwargs)

    with (
        patch("subprocess.run", side_effect=changing_head),
        pytest.raises(ValueError, match="changed during verification"),
    ):
        _observe_revision(entry, tmp_path)


def test_revision_source_rejects_worktree_change_after_first_clean_check(
    tmp_path: Path,
) -> None:
    registry = load_source_registry()
    entry = next(item for item in registry.entries if item.source_id == "perturb-hd-repository")
    checkout = tmp_path / "checkouts" / entry.checkout_path
    _initialize_git_repository(checkout)
    real_run = subprocess.run
    status_reads = 0

    def changing_worktree(*args: object, **kwargs: object):
        nonlocal status_reads
        command = args[0]
        result = real_run(*args, **kwargs)
        if isinstance(command, list) and "status" in command:
            status_reads += 1
            if status_reads == 1:
                (checkout / "late-change.py").write_text("pass\n", encoding="utf-8")
        return result

    with (
        patch("subprocess.run", side_effect=changing_worktree),
        pytest.raises(ValueError, match="changed during verification"),
    ):
        _observe_revision(entry, tmp_path)


def test_revision_source_uses_open_checkout_during_replace_and_restore(
    tmp_path: Path,
) -> None:
    registry = load_source_registry()
    entry = next(item for item in registry.entries if item.source_id == "perturb-hd-repository")
    checkout = tmp_path / "checkouts" / entry.checkout_path
    revision = _initialize_git_repository(checkout)
    replacement = tmp_path / "replacement-checkout"
    _initialize_git_repository(replacement)
    held = tmp_path / "held-checkout"
    calls = 0

    def swap_path(descriptor: int, *arguments: str):
        nonlocal calls
        result = _run_git_at(descriptor, *arguments)
        calls += 1
        if calls == 1:
            checkout.rename(held)
            replacement.rename(checkout)
        elif calls == 4:
            checkout.rename(replacement)
            held.rename(checkout)
        return result

    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.source_and_splits._run_git_at",
        side_effect=swap_path,
    ):
        assert _observe_revision(entry, tmp_path) == revision


def test_revision_source_rejects_directory_in_parent_worktree(tmp_path: Path) -> None:
    _initialize_git_repository(tmp_path)
    registry = load_source_registry()
    entry = next(item for item in registry.entries if item.source_id == "perturb-hd-repository")
    checkout = tmp_path / "checkouts" / entry.checkout_path
    checkout.mkdir(parents=True)

    with pytest.raises(ValueError, match="worktree root"):
        _observe_revision(entry, tmp_path)


def test_split_manifest_collapses_phenotypes_without_changing_membership() -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(
        [
            {"pert": pert, "split-1": split}
            for pheno in ("H1", "H2")
            for pert, split in (("A", "train"), ("B", "val"), ("C", "test"))
        ]
    )

    manifest = _split_manifest(
        frame,
        dataset_id="nadig_hepg2_essential_full",
        seed=1,
        environment_digest=f"sha256:{'a' * 64}",
    )

    assert [(member.perturbation, member.split) for member in manifest.members] == [
        ("A", "train"),
        ("B", "val"),
        ("C", "test"),
    ]
    assert manifest.evidence_source == "artifact-derived"


def test_split_manifest_omits_fully_unmapped_perturbations() -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(
        [
            {"pert": pert, "split-1": split}
            for pheno in ("H1", "H2")
            for pert, split in (
                ("A", "train"),
                ("B", "val"),
                ("C", "test"),
                ("unmapped", None),
            )
        ]
    )

    manifest = _split_manifest(
        frame,
        dataset_id="nadig_hepg2_essential_full",
        seed=1,
        environment_digest=f"sha256:{'a' * 64}",
    )

    assert {member.perturbation for member in manifest.members} == {"A", "B", "C"}


@pytest.mark.parametrize("invalid", ["holdout", 7])
def test_split_manifest_rejects_unknown_assignments(invalid: object) -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(
        [
            {"pert": "A", "split-1": "train"},
            {"pert": "B", "split-1": "val"},
            {"pert": "C", "split-1": "test"},
            {"pert": "D", "split-1": invalid},
        ]
    )

    with pytest.raises(ValueError, match="unsupported"):
        _split_manifest(
            frame,
            dataset_id="nadig_hepg2_essential_full",
            seed=1,
            environment_digest=f"sha256:{'a' * 64}",
        )


def test_split_manifest_rejects_conflicting_assignments() -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(
        [
            {"pert": "A", "split-1": "train"},
            {"pert": "A", "split-1": "test"},
            {"pert": "B", "split-1": "val"},
        ]
    )

    with pytest.raises(ValueError, match="conflicting"):
        _split_manifest(
            frame,
            dataset_id="nadig_hepg2_essential_full",
            seed=1,
            environment_digest=f"sha256:{'a' * 64}",
        )


def test_split_frame_reads_only_perturbations_and_membership(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    pq = pytest.importorskip("pyarrow.parquet")
    path = tmp_path / "effects.pq"
    pd.DataFrame(
        {
            "pert": ["A"],
            "split-1": ["train"],
            "split-2": ["val"],
            "split-3": ["test"],
            "mean_diff": [0.5],
        }
    ).to_parquet(path)
    membership_columns = ["pert", "split-1", "split-2", "split-3"]
    read = pq.ParquetFile.read

    def read_membership(source, *, columns):
        assert columns == membership_columns
        return read(source, columns=columns)

    with patch.object(pq.ParquetFile, "read", read_membership):
        frame = _read_split_frame(path)

    assert list(frame.columns) == membership_columns
    assert frame.iloc[0].tolist() == ["A", "train", "val", "test"]


def test_artifact_split_build_publishes_one_inconclusive_bundle(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(
        [
            {"pert": pert, "split-1": split, "split-2": split, "split-3": split}
            for pheno in ("H1", "H2")
            for pert, split in (("A", "train"), ("B", "val"), ("C", "test"))
        ]
    )

    @contextmanager
    def verified(_archive: Path):
        yield tmp_path, ANALYSIS_ARCHIVE_DIGEST

    stale = tmp_path / "output" / "split-build"
    stale.mkdir(parents=True)
    (stale / "stale").write_text("old", encoding="utf-8")
    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.verified_analysis_directory",
            verified,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits._read_split_frame",
            return_value=frame,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits._package_version",
            return_value="test",
        ),
    ):
        report = build_artifact_split_manifests(
            tmp_path / "analysis.zip",
            tmp_path / "output",
        )

    assert report.status == "inconclusive"
    bundle = tmp_path / "output" / "split-build"
    assert not (bundle / "stale").exists()
    assert len(tuple((bundle / "splits").glob("*.json"))) == 12
    disk_report = json.loads((bundle / "reports" / "split-build.json").read_text())
    assert disk_report["status"] == "inconclusive"


def test_imported_split_build_stays_inconclusive_without_owned_gears_receipt(
    tmp_path: Path,
) -> None:
    registry = _reviewed_test_registry()
    verification = PerturbHDSourceVerificationReport(
        scope="gate-b",
        status="passed",
        source_registry_digest=registry.digest,
        entries=tuple(
            _verified_source_evidence(registry, source_id) for source_id in GATE_B_SOURCE_IDS
        ),
    )
    verification_path = write_json_atomic(tmp_path / "source-report.json", verification)
    split_root = tmp_path / "generated"
    for dataset_id in DATASET_IDS:
        for seed in (1, 2, 3):
            path = split_root / dataset_id / "splits" / f"{dataset_id}_simulation_{seed}_0.75.pkl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(
                pickle.dumps(
                    {
                        "train": ["A+ctrl", "ctrl"],
                        "val": ["ctrl+B"],
                        "test": ["C+ctrl"],
                    }
                )
            )

    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
        return_value=registry,
    ):
        reference_build = _build_reference_split_bundle(tmp_path)
        report = build_imported_split_manifests(
            split_root,
            verification_path,
            reference_build,
            tmp_path / "output",
            environment_digest=f"sha256:{'b' * 64}",
        )

    assert report.status == "inconclusive"
    assert len(report.manifests) == 12
    assert report.missing_evidence == ("owned cell-gears 0.1.2 split-generation receipt",)
    bundled_source = PerturbHDSourceVerificationReport.model_validate_json(
        (tmp_path / "output" / "split-build" / "reports" / "source-verification.json").read_bytes()
    )
    assert bundled_source.digest == verification.digest
    paths = sorted((tmp_path / "output" / "split-build" / "splits").glob("*.json"))
    assert len(paths) == 12
    manifest = PerturbHDSplitManifest.model_validate_json(paths[0].read_bytes())
    assert manifest.evidence_source == "imported"
    assert [(item.perturbation, item.split) for item in manifest.members] == [
        ("A", "train"),
        ("B", "val"),
        ("C", "test"),
    ]


def test_imported_split_build_is_inconclusive_without_passed_sources(tmp_path: Path) -> None:
    verification = verify_sources(tmp_path / "cache", scope="gate-b")
    verification_path = write_json_atomic(tmp_path / "source-report.json", verification)
    reference_build = _build_reference_split_bundle(tmp_path)

    report = build_imported_split_manifests(
        tmp_path / "missing",
        verification_path,
        reference_build,
        tmp_path / "output",
        environment_digest=f"sha256:{'b' * 64}",
    )

    assert report.status == "inconclusive"
    assert not report.manifests
    assert report.missing_evidence
    assert not (tmp_path / "output" / "split-build" / "splits").exists()


def test_imported_split_build_fails_on_contradictory_passed_source_evidence(
    tmp_path: Path,
) -> None:
    registry = _reviewed_test_registry()
    entries = list(
        _verified_source_evidence(registry, source_id) for source_id in GATE_B_SOURCE_IDS
    )
    raw_index = next(
        index for index, entry in enumerate(entries) if entry.observed_sha256 is not None
    )
    entries[raw_index] = entries[raw_index].model_copy(
        update={"observed_sha256": f"sha256:{'f' * 64}"}
    )
    verification = PerturbHDSourceVerificationReport(
        scope="gate-b",
        status="passed",
        source_registry_digest=registry.digest,
        entries=tuple(entries),
    )
    verification_path = write_json_atomic(tmp_path / "source-report.json", verification)

    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
        return_value=registry,
    ):
        reference_build = _build_reference_split_bundle(tmp_path)
        report = build_imported_split_manifests(
            tmp_path / "missing",
            verification_path,
            reference_build,
            tmp_path / "output",
            environment_digest=f"sha256:{'b' * 64}",
        )

    assert report.status == "failed"
    assert report.errors
    assert not report.missing_evidence
    assert not report.manifests


def test_imported_split_build_fails_on_mixed_missing_and_contradictory_evidence(
    tmp_path: Path,
) -> None:
    registry = _reviewed_test_registry()
    entries = list(
        _verified_source_evidence(registry, source_id) for source_id in GATE_B_SOURCE_IDS
    )
    raw_indices = [
        index for index, entry in enumerate(entries) if entry.observed_sha256 is not None
    ]
    entries[raw_indices[0]] = entries[raw_indices[0]].model_copy(
        update={"observed_sha256": f"sha256:{'f' * 64}"}
    )
    entries[raw_indices[1]] = SourceVerificationEntry(
        source_id=entries[raw_indices[1]].source_id,
        status="missing",
        reason_code="file_missing",
    )
    verification = PerturbHDSourceVerificationReport(
        scope="gate-b",
        status="inconclusive",
        source_registry_digest=registry.digest,
        entries=tuple(entries),
    )
    verification_path = write_json_atomic(tmp_path / "source-report.json", verification)

    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
        return_value=registry,
    ):
        reference_build = _build_reference_split_bundle(tmp_path)
        report = build_imported_split_manifests(
            tmp_path / "missing",
            verification_path,
            reference_build,
            tmp_path / "output",
            environment_digest=f"sha256:{'b' * 64}",
        )

    assert report.status == "failed"
    assert report.errors
    assert not report.missing_evidence
    assert not report.manifests


def test_imported_split_build_keeps_present_unreviewed_bytes_inconclusive(
    tmp_path: Path,
) -> None:
    registry = _reviewed_test_registry()
    payload = registry.model_dump(mode="json")
    source = next(
        entry for entry in payload["entries"] if entry["source_id"] == "replogle-k562-essential"
    )
    source["identity_status"] = "unverified"
    source["sha256"] = None
    payload["entries"] = tuple(payload["entries"])
    registry = type(registry).model_validate(payload)
    entries = []
    for source_id in GATE_B_SOURCE_IDS:
        if source_id == source["source_id"]:
            entries.append(
                SourceVerificationEntry(
                    source_id=source_id,
                    status="unverified",
                    observed_size=source["expected_size"],
                    observed_sha256=f"sha256:{'e' * 64}",
                    license_id=source["license_id"],
                    reason_code="content_pin_unreviewed",
                )
            )
        else:
            entries.append(_verified_source_evidence(registry, source_id))
    verification = PerturbHDSourceVerificationReport(
        scope="gate-b",
        status="inconclusive",
        source_registry_digest=registry.digest,
        entries=tuple(entries),
    )
    verification_path = write_json_atomic(tmp_path / "source-report.json", verification)

    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.load_source_registry",
        return_value=registry,
    ):
        reference_build = _build_reference_split_bundle(tmp_path)
        report = build_imported_split_manifests(
            tmp_path / "missing",
            verification_path,
            reference_build,
            tmp_path / "output",
            environment_digest=f"sha256:{'b' * 64}",
        )

    assert report.status == "inconclusive"
    assert report.missing_evidence
    assert not report.errors
    assert not report.manifests


def test_official_split_pickle_cannot_load_globals(tmp_path: Path) -> None:
    path = tmp_path / "malicious.pkl"
    path.write_bytes(pickle.dumps(os.system))

    with pytest.raises(pickle.UnpicklingError, match="global objects"):
        _read_official_split_pickle(path)


def test_official_split_pickle_is_size_bounded(tmp_path: Path) -> None:
    path = tmp_path / "oversized.pkl"
    path.write_bytes(b"x" * (_MAX_SPLIT_PICKLE_BYTES + 1))

    with pytest.raises(ValueError, match="byte limit"):
        _read_official_split_pickle(path)


def _build_reference_split_bundle(tmp_path: Path) -> Path:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(
        [
            {"pert": pert, "split-1": split, "split-2": split, "split-3": split}
            for pheno in ("H1", "H2")
            for pert, split in (("A", "train"), ("B", "val"), ("C", "test"))
        ]
    )

    @contextmanager
    def verified(_archive: Path):
        yield tmp_path, ANALYSIS_ARCHIVE_DIGEST

    output = tmp_path / "reference"
    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits.verified_analysis_directory",
            verified,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits._read_split_frame",
            return_value=frame,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.source_and_splits._package_version",
            return_value="test",
        ),
    ):
        report = build_artifact_split_manifests(tmp_path / "analysis.zip", output)
    assert report.status == "inconclusive"
    return output / "split-build"


def _reviewed_test_registry():
    registry = load_source_registry()
    payload = registry.model_dump(mode="json")
    for entry in payload["entries"]:
        if entry["source_id"] not in GATE_B_SOURCE_IDS:
            continue
        entry["identity_status"] = "verified"
        entry["license_status"] = "known"
        entry["license_id"] = entry["license_id"] or "test-license"
        if entry["filename"] is not None:
            entry["expected_size"] = entry["expected_size"] or 1
            digest = hashlib.sha256(entry["source_id"].encode()).hexdigest()
            entry["sha256"] = f"sha256:{digest}"
            payload["entries"] = tuple(payload["entries"])
    return type(registry).model_validate(payload)


def _verified_source_evidence(registry, source_id: str) -> SourceVerificationEntry:
    entry = next(item for item in registry.entries if item.source_id == source_id)
    return SourceVerificationEntry(
        source_id=source_id,
        status="verified",
        observed_size=entry.expected_size,
        observed_sha256=entry.sha256,
        observed_revision=entry.revision,
        license_id=entry.license_id,
    )


def _initialize_git_repository(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "tracked.txt").write_text("evidence\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "tracked.txt"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=AlphaApollo Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-q",
            "-m",
            "fixture",
        ],
        check=True,
    )
    return subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.skipif(
    not os.environ.get("PERTURBHD_ANALYSIS_ARCHIVE"),
    reason="set PERTURBHD_ANALYSIS_ARCHIVE to the pinned official analysis_data.zip",
)
def test_builds_twelve_provisional_artifact_derived_split_manifests(tmp_path: Path) -> None:
    report = build_artifact_split_manifests(
        Path(os.environ["PERTURBHD_ANALYSIS_ARCHIVE"]),
        tmp_path,
    )

    assert report.status == "inconclusive", report.errors
    assert len(report.manifests) == 12
    assert {item.evidence_source for item in report.manifests} == {"artifact-derived"}
    paths = sorted((tmp_path / "split-build" / "splits").glob("*.json"))
    assert len(paths) == 12
    for path in paths:
        manifest = PerturbHDSplitManifest.model_validate_json(path.read_bytes())
        assert manifest.unit_id == path.stem
        assert manifest.test_perturbations
    disk_report = json.loads(
        (tmp_path / "split-build" / "reports" / "split-build.json").read_text()
    )
    assert disk_report["status"] == "inconclusive"
