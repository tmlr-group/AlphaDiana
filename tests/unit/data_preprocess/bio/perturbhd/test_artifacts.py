from __future__ import annotations

import io
import json
import os
import stat
import zipfile
from pathlib import Path

import pytest

from alphadiana.data_preprocess.bio.perturbhd import (
    ANALYSIS_ARCHIVE_DIGEST,
    run_official_archive_conformance,
)
from alphadiana.data_preprocess.bio.perturbhd import conformance as artifact_module
from alphadiana.data_preprocess.bio.perturbhd.conformance import (
    _aggregate_standard_error,
    _cell,
    _extract_verified,
    _finite_predictions,
    _official_aggregate,
    _rank_hits,
    _snapshot_digest,
    verify_analysis_archive,
    write_conformance_report,
)
from alphadiana.data_preprocess.bio.perturbhd.contracts import (
    CANONICAL_METRIC_IMPLEMENTATION_DIGEST,
    DATASET_IDS,
    DISPLAY_METHODS,
    OFFICIAL_EVALUATED_STREAMS,
    PerturbHDConformanceCell,
    PerturbHDConformanceReport,
    PerturbHDConformanceUnit,
    unit_id,
)

SHA_A = f"sha256:{'a' * 64}"


def test_rank_hits_uses_floor_clamp_and_keeps_boundary_ties() -> None:
    pd = pytest.importorskip("pandas")
    np = pytest.importorskip("numpy")
    effects = pd.Series([100.0, 99.0, 99.0, *range(97)])

    hits = _rank_hits(effects, np)

    assert int(hits.sum()) == 3
    assert hits.iloc[:3].all()


def test_display_match_is_diagnostic_and_both_metrics_use_unrounded_tolerance() -> None:
    budget = _cell(
        metric="recall_at_budget",
        dataset_id="nadig_jurkat_essential_full",
        method="GEARS",
        actual=0.1004,
        official=0.10049,
        tolerance=1e-6,
        tie_path=False,
    )
    fdr = _cell(
        metric="recall_at_fdr",
        dataset_id="nadig_jurkat_essential_full",
        method="Claude",
        actual=0.1004,
        official=0.10049,
        tolerance=1e-6,
        tie_path=False,
    )

    assert budget.displayed_match and not budget.passed
    assert fdr.displayed_match and not fdr.passed


def test_nan_scores_move_to_a_finite_floor_but_infinities_fail() -> None:
    pd = pytest.importorskip("pandas")
    np = pytest.importorskip("numpy")
    frame = pd.DataFrame(
        {
            "pheno": ["H", "H", "H"],
            "hit_score": [1.0, np.nan, np.nan],
        }
    )

    normalized, tie_path = _finite_predictions(frame, np)

    assert tie_path
    assert np.isfinite(normalized["hit_score"]).all()
    assert normalized["hit_score"].iloc[1] == normalized["hit_score"].iloc[2]
    assert normalized["hit_score"].iloc[1] < 1.0
    for invalid in (np.inf, -np.inf):
        with pytest.raises(ValueError, match="infinite"):
            _finite_predictions(pd.DataFrame({"pheno": ["H"], "hit_score": [invalid]}), np)
    with pytest.raises(ValueError, match="only missing"):
        _finite_predictions(pd.DataFrame({"pheno": ["H"], "hit_score": [np.nan]}), np)


def test_official_aggregate_requires_exact_finite_seed_phenotype_grid() -> None:
    pd = pytest.importorskip("pandas")
    rows = [
        {
            "dataset": "nadig_hepg2_essential_full",
            "model": "gears-tabpfn_100pcs",
            "split_gem": True,
            "ascending": False,
            "target_budget": 0.05,
            "seed": seed,
            "pheno": f"H{phenotype:02d}",
            "recall": 0.25,
        }
        for seed in (1, 2, 3)
        for phenotype in range(50)
    ]
    table = pd.DataFrame(rows)

    assert (
        _official_aggregate(
            table,
            "nadig_hepg2_essential_full",
            "gears-tabpfn_100pcs",
            "target_budget",
            0.05,
        )
        == 0.25
    )
    mutations = (
        table.iloc[:-1],
        pd.concat([table, table.iloc[[0]]], ignore_index=True),
        table.assign(recall=lambda frame: frame["recall"].mask(frame.index == 0, float("nan"))),
    )
    for mutation in mutations:
        with pytest.raises(ValueError):
            _official_aggregate(
                mutation,
                "nadig_hepg2_essential_full",
                "gears-tabpfn_100pcs",
                "target_budget",
                0.05,
            )


def _passed_report() -> PerturbHDConformanceReport:
    units = tuple(
        PerturbHDConformanceUnit(
            unit_id=unit_id(dataset, seed),
            official_aligned_rows=100,
            perturbations=2,
            phenotypes=50,
            official_evaluated_streams=OFFICIAL_EVALUATED_STREAMS,
        )
        for dataset in DATASET_IDS
        for seed in (1, 2, 3)
    )
    cells = tuple(
        PerturbHDConformanceCell(
            metric=metric,
            dataset_id=dataset,
            method=method,
            actual=0.25,
            official=0.25,
            absolute_error=0.0,
            tolerance=1e-6,
            tie_path=False,
            displayed_match=True,
            passed=True,
        )
        for dataset in DATASET_IDS
        for method in DISPLAY_METHODS
        for metric in ("recall_at_budget", "recall_at_fdr")
    )
    return PerturbHDConformanceReport(
        status="passed",
        upstream_revision="36620ca45f18fb088dd894cea5336744524dff0a",
        analysis_archive_digest=ANALYSIS_ARCHIVE_DIGEST,
        adapter_revision="alphaapollo-perturbhd-conformance-v1",
        metric_implementation_digest=CANONICAL_METRIC_IMPLEMENTATION_DIGEST,
        environment={
            "python": "3.12.12",
            "numpy": "2.5.1",
            "pandas": "3.0.5",
            "pyarrow": "25.0.1",
            "monte_carlo_error_repeats": "10",
        },
        units=units,
        cells=cells,
    )


def test_passed_report_requires_exact_unique_units_cells_and_derived_evidence() -> None:
    report = _passed_report()
    payload = report.model_dump(mode="json")
    payload["cells"][-1] = payload["cells"][0]
    with pytest.raises(ValueError, match="duplicate cells"):
        PerturbHDConformanceReport.model_validate_json(json.dumps(payload))

    payload = report.model_dump(mode="json")
    payload["metric_implementation_digest"] = SHA_A
    with pytest.raises(ValueError, match="metric_implementation_digest"):
        PerturbHDConformanceReport.model_validate_json(json.dumps(payload))

    payload = report.model_dump(mode="json")
    payload["cells"][0]["absolute_error"] = 0.5
    with pytest.raises(ValueError, match="absolute_error"):
        PerturbHDConformanceReport.model_validate_json(json.dumps(payload))

    mutations = (
        ("tolerance", 1e-3, "tolerance"),
        ("displayed_match", False, "displayed_match"),
        ("passed", False, "passed flag"),
        ("monte_carlo_standard_error", 0.0, "only tie-path"),
    )
    for field, value, message in mutations:
        payload = report.model_dump(mode="json")
        payload["cells"][0][field] = value
        with pytest.raises(ValueError, match=message):
            PerturbHDConformanceReport.model_validate_json(json.dumps(payload))

    payload = report.model_dump(mode="json")
    payload["units"][-1] = payload["units"][0]
    with pytest.raises(ValueError, match="duplicate units"):
        PerturbHDConformanceReport.model_validate_json(json.dumps(payload))

    payload = report.model_dump(mode="json")
    payload["environment"]["numpy"] = "2.5.2"
    with pytest.raises(ValueError, match="2.5.1"):
        PerturbHDConformanceReport.model_validate_json(json.dumps(payload))


def test_monte_carlo_standard_error_uses_aggregate_repeat_distribution() -> None:
    value = _aggregate_standard_error(((0.0, 1.0), (0.0, 1.0), (0.0, 1.0)))

    assert value == pytest.approx(2**-0.5)
    with pytest.raises(ValueError, match="rectangular"):
        _aggregate_standard_error(((0.0,), (0.0, 1.0)))


def test_archive_verification_rejects_symlinks_and_wrong_size(tmp_path: Path) -> None:
    wrong = tmp_path / "analysis.zip"
    wrong.write_bytes(b"not the official archive")
    with pytest.raises(ValueError, match="size"):
        verify_analysis_archive(wrong)
    symlink = tmp_path / "link.zip"
    symlink.symlink_to(wrong)
    with pytest.raises(FileNotFoundError, match="symlink"):
        verify_analysis_archive(symlink)


def test_archive_snapshot_is_independent_of_later_source_mutation() -> None:
    source = io.BytesIO(b"original archive bytes")
    snapshot = io.BytesIO()

    digest = _snapshot_digest(source, snapshot)
    source.seek(0)
    source.write(b"mutated!")

    snapshot.seek(0)
    assert snapshot.read() == b"original archive bytes"
    assert digest.startswith("sha256:")


@pytest.mark.parametrize(
    "member",
    [
        "../outside",
        "/absolute",
        "analysis_data/../../outside",
        r"analysis_data\..\..\outside",
        r"analysis_data/C:\outside",
    ],
)
def test_archive_extraction_rejects_cross_platform_traversal(tmp_path: Path, member: str) -> None:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr(member, b"bad")
    payload.seek(0)

    with zipfile.ZipFile(payload) as archive, pytest.raises(ValueError, match="unsafe"):
        _extract_verified(archive, tmp_path)


def _archive_with_members(*members: tuple[zipfile.ZipInfo | str, bytes]) -> zipfile.ZipFile:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        for member, content in members:
            archive.writestr(member, content)
    payload.seek(0)
    return zipfile.ZipFile(payload)


def test_archive_extraction_rejects_symlink_members(tmp_path: Path) -> None:
    member = zipfile.ZipInfo("analysis_data/link")
    member.create_system = 3
    member.external_attr = (stat.S_IFLNK | 0o777) << 16
    with _archive_with_members((member, b"target")) as archive:
        with pytest.raises(ValueError, match="symlink"):
            _extract_verified(archive, tmp_path)


@pytest.mark.parametrize(
    ("limit", "message"),
    [
        ("_MAX_ARCHIVE_MEMBERS", "too many members"),
        ("_MAX_MEMBER_BYTES", "member is too large"),
        ("_MAX_UNCOMPRESSED_BYTES", "uncompressed size"),
    ],
)
def test_archive_extraction_enforces_resource_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str, message: str
) -> None:
    monkeypatch.setattr(artifact_module, limit, 0)
    with _archive_with_members(("analysis_data/value", b"x")) as archive:
        with pytest.raises(ValueError, match=message):
            _extract_verified(archive, tmp_path)


def test_report_publication_atomically_replaces_stale_bytes(tmp_path: Path) -> None:
    output = tmp_path / "reports" / "conformance.json"
    output.parent.mkdir()
    output.write_text("stale", encoding="utf-8")

    write_conformance_report(_passed_report(), output)

    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "passed"
    assert not list(output.parent.glob("*.tmp"))


@pytest.mark.skipif(
    not os.environ.get("PERTURBHD_ANALYSIS_ARCHIVE"),
    reason="set PERTURBHD_ANALYSIS_ARCHIVE to the pinned official analysis_data.zip",
)
def test_official_artifact_conformance() -> None:
    report = run_official_archive_conformance(Path(os.environ["PERTURBHD_ANALYSIS_ARCHIVE"]))

    assert report.status == "passed", report.errors
    assert report.analysis_archive_digest == ANALYSIS_ARCHIVE_DIGEST
    assert len(report.units) == 12
    assert len(report.cells) == 56
    budget = [cell for cell in report.cells if cell.metric == "recall_at_budget"]
    fdr = [cell for cell in report.cells if cell.metric == "recall_at_fdr"]
    assert len(budget) == len(fdr) == 28
    assert max(cell.absolute_error for cell in budget) <= 1e-6
    assert max(cell.absolute_error for cell in fdr) <= 1e-3
    assert all(cell.monte_carlo_standard_error is not None for cell in fdr if cell.tie_path)
