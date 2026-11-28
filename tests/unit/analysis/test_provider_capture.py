"""Captured provider summaries establish usage, not native message causality."""
import json
from pathlib import Path
import pytest
from alphadiana.results.inspection.provider_capture import read_requests


def bound(tmp_path, fixture):
    for name, rows in [("provider_requests.jsonl", fixture["requests"]), ("provider_responses.jsonl", fixture["responses"])]:
        (tmp_path / name).write_text("".join(json.dumps(row) + "\n" for row in rows))
    class Source:
        def provenance_path(self, path):
            return path

        def observation_source(self, record):
            return self

        def sidecar(self, suffix):
            return None

        def workspace_file(self, record, name):
            return tmp_path / name
    return Source()


def capture():
    return json.loads(Path("tests/fixtures/sweagent-provider-capture.json").read_text())


def test_captured_usage_joins_by_identity_not_line_order(tmp_path):
    fixture = capture()
    fixture["responses"].reverse()
    rows = read_requests(bound(tmp_path, fixture), {"metadata": fixture["metadata"]})
    assert len(rows) == 17
    assert sum(row["input_tokens"] for row in rows) == 193694
    assert sum(row["output_tokens"] for row in rows) == 1172
    assert all(row["usage_status"] == "measured" for row in rows)
    assert all("unavailable" in row["native_history_join"] for row in rows)


def test_duplicate_provider_identity_is_rejected(tmp_path):
    fixture = capture()
    fixture["responses"][1]["call_id"] = fixture["responses"][0]["call_id"]
    with pytest.raises(ValueError, match="duplicate"):
        read_requests(bound(tmp_path, fixture), {})


def test_missing_response_is_unknown_and_cannot_claim_complete(tmp_path):
    fixture = capture()
    fixture["responses"].pop()
    source = bound(tmp_path, fixture)
    rows = read_requests(source, {})
    assert rows[-1]["output_tokens"] is None
    with pytest.raises(ValueError, match="counts disagree"):
        read_requests(source, {"metadata": fixture["metadata"]})


def test_generated_content_rejects_zero_placeholder_usage(tmp_path):
    fixture = capture()
    fixture["responses"][0].update(prompt_tokens=0, completion_tokens=0, tool_call_counts=[1])
    rows = read_requests(bound(tmp_path, fixture), {})
    assert rows[0]["usage_status"] == "conflicting_zero"
    assert rows[0]["input_tokens"] is None and rows[0]["output_tokens"] is None
