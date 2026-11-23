from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from alphadiana.scorer.bio.image_entrypoint import evaluate_request, main


def _bundle() -> dict[str, object]:
    return {
        "schema_version": 1,
        "unit_id": "dataset-seed1",
        "grading_config_digest": f"sha256:{'a' * 64}",
        "budget": 0.5,
        "fdr": 0.2,
        "rows": [
            {"pert": "A", "pheno": "H1", "hit": True},
            {"pert": "B", "pheno": "H1", "hit": False},
            {"pert": "A", "pheno": "H2", "hit": False},
            {"pert": "B", "pheno": "H2", "hit": True},
        ],
    }


def _request() -> dict[str, object]:
    return {
        "schema_version": 1,
        "submissions": {
            "candidate": [
                {"pert": "B", "pheno": "H2", "hit_score": 4.0},
                {"pert": "A", "pheno": "H1", "hit_score": 3.0},
                {"pert": "B", "pheno": "H1", "hit_score": 2.0},
                {"pert": "A", "pheno": "H2", "hit_score": 1.0},
            ]
        },
    }


def test_image_entrypoint_returns_only_aggregate_metrics() -> None:
    result = evaluate_request(_bundle(), _request())

    assert set(result) == {"schema_version", "aggregates"}
    aggregates = result["aggregates"]
    assert isinstance(aggregates, dict)
    assert set(aggregates["candidate"]) == {"recall_at_budget", "recall_at_fdr"}
    assert "hit" not in json.dumps(result)


def test_image_entrypoint_refuses_incomplete_ranking() -> None:
    request = _request()
    request["submissions"]["candidate"].pop()  # type: ignore[index]

    with pytest.raises(ValueError, match="exactly cover"):
        evaluate_request(_bundle(), request)


def test_image_entrypoint_redacts_bundle_and_request_failures(tmp_path: Path) -> None:
    protected = "SECRET_LABEL_AND_PATH"
    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text(protected, encoding="utf-8")
    stdout = io.StringIO()

    exit_code = main(
        bundle_path=bundle_path,
        stdin=io.StringIO(json.dumps(_request())),
        stdout=stdout,
    )

    assert exit_code == 1
    assert stdout.getvalue() == ""
