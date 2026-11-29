"""Contract tests for the reviewed 136-row HorizonMath qualification index."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from alphadiana.data_preprocess.math.horizon_math import qualification as qualification_module
from alphadiana.data_preprocess.math.horizon_math.qualification import (
    CATALOG_SHA256,
    COMMON_DEPENDENCIES,
    QUALIFICATION_PATH,
    HorizonMathQualificationError,
    load_qualification,
)

HORIZON_ROOT = Path(__file__).resolve().parents[4] / "examples" / "math" / "horizon_math"
UPSTREAM_ROOT = HORIZON_ROOT / "upstream"


@pytest.fixture
def offline_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path]:
    """Build prompt-free catalog identities so fresh-clone tests need no checkout."""

    manifest = json.loads(QUALIFICATION_PATH.read_text())
    records = []
    for row in manifest["tasks"]:
        mechanism = row["mechanism"]
        if mechanism.startswith("numeric_"):
            mode = "ground_truth_computable"
            output_type = "function" if mechanism == "numeric_function" else "constant"
        else:
            mode = "benchmark_best_known" if mechanism == "objective" else "new_construction"
            output_type = "construction"
        records.append(
            {
                "id": row["task_id"],
                "prompt": f"Offline identity fixture for {row['task_id']}.",
                "output_type": output_type,
                "domain": "offline_fixture",
                "evaluation_mode": mode,
                "solvability": 0,
                "source_url": row["source_url"],
            }
        )

    root = tmp_path / "HorizonMath"
    data = root / "data"
    data.mkdir(parents=True)
    catalog_bytes = json.dumps(records, separators=(",", ":")).encode()
    (data / "problems_full.json").write_bytes(catalog_bytes)
    for row in manifest["tasks"]:
        verifier = root / row["verifier_path"]
        verifier.parent.mkdir(parents=True, exist_ok=True)
        verifier.touch(exist_ok=True)

    catalog_sha256 = hashlib.sha256(catalog_bytes).hexdigest()
    monkeypatch.setattr(qualification_module, "CATALOG_SHA256", catalog_sha256)
    manifest["catalog_sha256"] = catalog_sha256
    manifest_path = tmp_path / "qualification.json"
    manifest_path.write_text(json.dumps(manifest))
    return root, manifest_path


@pytest.fixture
def rows(offline_catalog: tuple[Path, Path]) -> tuple[dict[str, object], ...]:
    root, manifest_path = offline_catalog
    return load_qualification(root, qualification_path=manifest_path)


def test_qualification_exactly_covers_the_audited_index(
    rows: tuple[dict[str, object], ...],
) -> None:
    assert len(rows) == 136
    assert [row["task_index"] for row in rows] == list(range(136))
    assert len({row["task_id"] for row in rows}) == 136
    assert Counter(row["mechanism"] for row in rows) == {
        "numeric_constant": 56,
        "numeric_function": 15,
        "objective": 33,
        "binary": 32,
    }
    assert Counter(row["feedback"] for row in rows) == {
        "numeric-only": 71,
        "graded": 33,
        "binary": 32,
    }


def test_manifest_is_audit_metadata_not_a_copy_of_private_evaluation_data() -> None:
    payload = json.loads(QUALIFICATION_PATH.read_text())
    forbidden = {"prompt", "numeric_value", "test_points", "baseline_value", "answer"}

    assert payload["catalog_sha256"] == CATALOG_SHA256
    assert len(payload["tasks"]) == 136
    assert all(not forbidden.intersection(row) for row in payload["tasks"])
    assert all(len(row["evidence"]) == 1 for row in payload["tasks"])
    readme = QUALIFICATION_PATH.with_name("README.md").read_text()
    for ref in payload["evidence_sources"].values():
        filename, anchor = ref.split("#", 1)
        assert filename == "README.md"
        assert f"### {anchor.replace('-', ' ').capitalize()}" in readme


@pytest.mark.parametrize(
    ("index", "math_status", "disposition"),
    (
        (10, "unclear", "conditional"),
        (15, "open", "conditional"),
        (16, "open", "core"),
        (33, "open", "conditional"),
        (35, "known", "exclude"),
        (36, "open", "conditional"),
        (63, "unclear", "conditional"),
        (64, "unclear", "conditional"),
        (65, "unclear", "conditional"),
        (73, "unclear", "conditional"),
        (75, "unclear", "conditional"),
        (81, "unclear", "conditional"),
        (82, "open", "conditional"),
        (86, "unclear", "exclude"),
        (87, "unclear", "conditional"),
        (88, "unclear", "conditional"),
        (96, "unclear", "binary_only"),
        (97, "unclear", "binary_only"),
        (109, "unclear", "conditional"),
    ),
)
def test_source_audit_overrides_are_preserved(
    rows: tuple[dict[str, object], ...],
    index: int,
    math_status: str,
    disposition: str,
) -> None:
    row = rows[index]

    assert row["math_status"] == math_status
    assert row["disposition"] == disposition


def test_math_status_preserves_source_audit_exceptions(
    rows: tuple[dict[str, object], ...],
) -> None:
    assert rows[31]["math_status"] == "open"
    assert rows[35]["math_status"] == "known"
    assert rows[10]["math_status"] == "unclear"


def test_returned_dependencies_include_cli_startup_and_task_requirements(
    rows: tuple[dict[str, object], ...],
) -> None:
    assert set(COMMON_DEPENDENCIES).issubset(rows[0]["dependencies"])
    assert "mpmath" in rows[0]["dependencies"]
    assert {"networkx", "sympy", "SageMath"}.issubset(rows[36]["dependencies"])
    assert {"numpy", "fpylll", "cysignals"}.issubset(rows[65]["dependencies"])
    assert "SageMath" in rows[96]["dependencies"]


def test_loader_rejects_a_different_catalog(
    offline_catalog: tuple[Path, Path],
) -> None:
    root, manifest_path = offline_catalog
    catalog_path = root / "data" / "problems_full.json"
    catalog = json.loads(catalog_path.read_text())
    catalog[0]["id"] = "changed_identity"
    catalog_path.write_text(json.dumps(catalog))

    with pytest.raises(HorizonMathQualificationError, match="pinned catalog SHA-256"):
        load_qualification(root, qualification_path=manifest_path)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("task_id", "wrong_id", "does not match catalog task"),
        ("mechanism", "binary", "mechanism does not match"),
        ("feedback", "graded", "feedback does not match"),
        ("source_url", "https://example.invalid", "source_url does not match"),
    ),
)
def test_loader_rejects_manifest_catalog_drift(
    tmp_path: Path,
    offline_catalog: tuple[Path, Path],
    field: str,
    value: str,
    message: str,
) -> None:
    root, manifest_path = offline_catalog
    payload = json.loads(manifest_path.read_text())
    payload["tasks"][0][field] = value
    changed = tmp_path / "qualification.json"
    changed.write_text(json.dumps(payload))

    with pytest.raises(HorizonMathQualificationError, match=message):
        load_qualification(root, qualification_path=changed)


def test_loader_accepts_evidence_references_from_an_explicit_manifest(
    tmp_path: Path,
    offline_catalog: tuple[Path, Path],
) -> None:
    root, manifest_path = offline_catalog
    payload = json.loads(manifest_path.read_text())
    legacy_ref = "https://example.invalid/previous-audit"
    payload["evidence_sources"]["0-39"] = legacy_ref
    for row in payload["tasks"][:40]:
        row["evidence"] = [legacy_ref]
    changed = tmp_path / "qualification.json"
    changed.write_text(json.dumps(payload))

    rows = load_qualification(root, qualification_path=changed)
    assert rows[39]["evidence"] == [legacy_ref]
    assert rows[40]["evidence"] == [payload["evidence_sources"]["40-79"]]


def test_real_pinned_catalog_identity_when_checkout_is_available() -> None:
    catalog_path = UPSTREAM_ROOT / "data" / "problems_full.json"
    if not catalog_path.is_file():
        pytest.skip("external pinned HorizonMath checkout is not installed")

    rows = load_qualification(UPSTREAM_ROOT)
    catalog = json.loads(catalog_path.read_text())

    assert [row["task_id"] for row in rows] == [record["id"] for record in catalog]
    assert catalog[31]["solvability"] == 0
    assert rows[31]["math_status"] == "open"
    assert catalog[35]["solvability"] == 2
    assert rows[35]["math_status"] == "known"
