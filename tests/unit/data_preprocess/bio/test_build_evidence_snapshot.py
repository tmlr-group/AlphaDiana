"""Preparation must not publish an empty capture that the v1 reader rejects."""

from __future__ import annotations

import hashlib
import json

import pytest
from alphacore_cli.evaluation import bio_snapshot as cli

from alphadiana.data_preprocess.bio import build_evidence_snapshot as builder


@pytest.fixture
def source(monkeypatch):
    def configure(replies):
        responses = iter(replies)
        monkeypatch.setattr(
            builder, "_get_json", lambda *_args, **_kwargs: next(responses)
        )
        monkeypatch.setattr(builder.time, "sleep", lambda _: None)

    return configure


def test_successful_zero_result_acquisition_is_unsupported(source):
    source([{"esearchresult": {"idlist": []}}])
    with pytest.raises(
        builder.EmptyCaptureUnsupported, match="empty_capture_unsupported"
    ):
        builder.build_snapshot(builder.SnapshotRequest(candidate_ids=("STAT1",)))


@pytest.mark.parametrize("existing", [False, True])
def test_empty_capture_cli_preserves_output_files(source, tmp_path, capsys, existing):
    source([{"esearchresult": {"idlist": []}}])
    output = tmp_path / "snapshot.jsonl"
    provenance = output.with_suffix(".provenance.json")
    if existing:
        output.write_bytes(b"previous snapshot")
        provenance.write_bytes(b"previous provenance")

    assert cli.main(["--candidate", "STAT1", "--out", str(output)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err) == {
        "status": "unsupported",
        "error": {"code": "empty_capture_unsupported"},
    }
    if existing:
        assert output.read_bytes() == b"previous snapshot"
        assert provenance.read_bytes() == b"previous provenance"
    else:
        assert not output.exists()
        assert not provenance.exists()


@pytest.mark.parametrize(
    "response",
    [{"esearchresult": {"ERROR": "source unavailable"}}, {"esearchresult": {}}],
)
def test_source_failure_is_not_classified_as_empty_capture(source, tmp_path, response):
    source([response])
    output = tmp_path / "snapshot.jsonl"
    with pytest.raises(RuntimeError, match="public source"):
        cli.main(["--candidate", "STAT1", "--out", str(output)])
    assert not output.exists()
    assert not output.with_suffix(".provenance.json").exists()


def test_partial_matches_publish_only_acquired_records(source, tmp_path, capsys):
    source(
        [
            {"esearchresult": {"idlist": []}},
            {"esearchresult": {"idlist": ["123"]}},
            {"result": {"123": {"title": "Example", "pubdate": "2026"}}},
        ]
    )
    output = tmp_path / "snapshot.jsonl"
    assert (
        cli.main(
            ["--candidate", "ABSENT", "--candidate", "STAT1", "--out", str(output)]
        )
        == 0
    )
    provenance = json.loads(output.with_suffix(".provenance.json").read_text())
    payload = output.read_bytes()
    assert (
        provenance["snapshot_digest"] == f"sha256:{hashlib.sha256(payload).hexdigest()}"
    )
    rows = [json.loads(line) for line in payload.splitlines()]
    assert len(rows) == 1
    assert rows[0]["candidate_id"] == "STAT1"
    assert rows[0]["record_id"] == "PMID:123"
    assert capsys.readouterr().err == ""


def test_preparation_exports_retain_both_snapshot_and_perturbhd_contracts():
    from alphadiana.data_preprocess import bio
    from alphadiana.data_preprocess.bio import perturbhd

    assert bio.build_snapshot is builder.build_snapshot
    assert bio.PerturbHDTaskContract is perturbhd.PerturbHDTaskContract
    assert bio.TASK_PACKAGE_SCHEMA_VERSION == 2


@pytest.mark.parametrize(
    "entry", [{"error": "unavailable"}, {}, {"title": None}, {"title": 42}]
)
def test_bad_summary_is_not_published_as_evidence(source, tmp_path, entry):
    source([{"esearchresult": {"idlist": ["123"]}}, {"result": {"123": entry}}])
    output = tmp_path / "snapshot.jsonl"
    with pytest.raises(RuntimeError, match="public source"):
        cli.main(["--candidate", "STAT1", "--out", str(output)])
    assert not output.exists()
    assert not output.with_suffix(".provenance.json").exists()


@pytest.mark.parametrize("ids", [[None], [123], ["bad"], ["123", "123"]])
def test_bad_identifiers_fail_before_summary_fetch(source, ids):
    source([{"esearchresult": {"idlist": ids}}])
    with pytest.raises(RuntimeError, match="PMID"):
        builder.build_snapshot(builder.SnapshotRequest(candidate_ids=("STAT1",)))


def test_empty_searches_still_observe_request_spacing(source, monkeypatch):
    source([{"esearchresult": {"idlist": []}}] * 2)
    sleeps = []
    monkeypatch.setattr(builder.time, "sleep", sleeps.append)
    with pytest.raises(builder.EmptyCaptureUnsupported):
        builder.build_snapshot(builder.SnapshotRequest(candidate_ids=("A", "B")))
    assert sleeps == [builder._MIN_REQUEST_INTERVAL_S] * 2


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_ids": "IRF1"},
        {"candidate_ids": (" ",)},
        {"candidate_ids": (42,)},
        {"records_per_candidate": True},
        {"records_per_candidate": 1.5},
        {"query_template": "{candidate} {undeclared}"},
        {"evidence_kind": "unknown"},
    ],
)
def test_invalid_capture_request_fails_before_acquisition(changes):
    with pytest.raises(ValueError):
        builder.SnapshotRequest(**({"candidate_ids": ("IRF1",)} | changes))


def test_capture_candidate_sequence_cannot_mutate_after_binding():
    candidates = ["IRF1"]
    request = builder.SnapshotRequest(candidate_ids=candidates)
    digest = request.query_digest
    candidates.append("STAT1")
    assert request.candidate_ids == ("IRF1",)
    assert request.query_digest == digest
