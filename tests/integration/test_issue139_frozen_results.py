"""Historical result semantics retain exact statuses, latest attempts and units."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from alphadiana.results.artifacts import Artifacts
from alphadiana.results.statistics import compute_reliability_summary, latest_samples
from alphadiana.results.status import infer_score_status


_FIXTURE = Path(__file__).parent / "fixtures/issue139_frozen_results.json"


@pytest.mark.parametrize("index", [0, 1], ids=["named-tasks", "count-only-manifest"])
def test_historical_result_views_match_frozen_main_without_rewriting_evidence(tmp_path, index):
    frozen = json.loads(_FIXTURE.read_text())
    case = frozen["cases"][index]
    source = tmp_path / "results.jsonl"
    source.write_text("".join(json.dumps(row) + "\n" for row in case["records"]))
    raw = source.read_bytes()
    records = Artifacts(source).records()
    before = deepcopy(records)
    # The stored history includes a superseded success, a later failed retry,
    # explicit zero contribution, a verifier error and an out-of-plan task.
    assert [infer_score_status(row) for row in case["records"]] == case["expected_statuses"]
    assert latest_samples(records) == case["expected_latest"]
    assert compute_reliability_summary(records, case["manifest"]) == case["expected_reliability"]
    assert records == before
    assert source.read_bytes() == raw
