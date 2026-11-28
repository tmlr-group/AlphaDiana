"""Persisted sample populations agree across current insight artifacts."""

import csv
import json

import pytest

from alphadiana.analysis.commands import behavior_insights
from alphadiana.analysis.insights.corpus import (
    CorpusSpec,
    inventory_corpus_spec,
    load_selected_task_records,
)
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.results.reader import load_run_bundle
from alphadiana.results.statistics import latest_samples
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult


def corpus(tmp_path):
    return CorpusSpec(
        label="fixture",
        benchmark="custom",
        harness="openclaw",
        model_label="fixture-model",
        results_dir=tmp_path,
        run_id="fixture",
        source_kind="repo",
        public_ref="fixture",
        env_var=None,
    )


def saved_record(*, correct=True, score_status="valid_scored", text="Old evidence"):
    return {
        "task_id": "task",
        "sample_index": 0,
        "correct": correct,
        "score": int(correct) if correct is not None else None,
        "score_status": score_status,
        "trajectory": [{"type": "assistant", "content": text}],
    }


def write_history(spec, records, task_view=None):
    path = spec.results_dir / f"{spec.run_id}.jsonl"
    path.write_text("".join(json.dumps(record) + "\n" for record in records))
    if task_view is not None:
        tasks = spec.results_dir / spec.run_id / "tasks"
        tasks.mkdir(parents=True)
        (tasks / "task.json").write_text(json.dumps(task_view))


@pytest.mark.parametrize("keep_jsonl", [True, False])
def test_writer_bundle_and_insight_inventory_retain_all_samples(tmp_path, keep_jsonl):
    spec = corpus(tmp_path)
    store = ResultStore(str(tmp_path), spec.run_id)
    task = BenchmarkTask("task", "Return two", "2")
    for index, correct in enumerate([False, True]):
        store.append(
            task,
            AgentResponse("2" if correct else "1"),
            ScoreResult(correct, float(correct), "2", "2" if correct else "1"),
            sample_index=index,
        )
    if not keep_jsonl:
        (tmp_path / f"{spec.run_id}.jsonl").unlink()
    bundle = load_run_bundle(tmp_path, spec.run_id)
    assert [row["sample_index"] for row in bundle.task_records["task"]] == [0, 1]
    assert [row["sample_index"] for row in load_selected_task_records(bundle)] == [0, 1]
    inventory = inventory_corpus_spec(spec)
    assert inventory.selected_records == inventory.valid_scored == 2
    assert inventory.behavioral_correct == inventory.behavioral_wrong == 1
    assert inventory.missing_samples == 0


@pytest.mark.parametrize(
    "latest",
    [
        saved_record(
            correct=None, score_status="provider_error", text="Latest failure"
        ),
        saved_record(correct=False, text="Latest changed answer"),
    ],
    ids=["provider-error", "changed-success"],
)
@pytest.mark.parametrize("task_view_kind", ["absent", "stale", "current"])
def test_current_insights_use_canonical_latest_attempt(
    tmp_path, latest, task_view_kind
):
    spec = corpus(tmp_path)
    previous = saved_record()
    task_view = {"absent": None, "stale": [previous], "current": [latest]}[
        task_view_kind
    ]
    write_history(spec, [previous, latest], task_view)
    bundle = load_run_bundle(tmp_path, spec.run_id)
    before = json.dumps(bundle.records, sort_keys=True)
    selected = load_selected_task_records(bundle)
    assert selected == latest_samples(bundle.records)
    assert selected[0]["trajectory"] == latest["trajectory"]
    assert json.dumps(bundle.records, sort_keys=True) == before
    inventory = inventory_corpus_spec(spec)
    assert inventory.behavioral_correct == 0
    assert inventory.error_records == (latest["score_status"] == "provider_error")
    assert inventory.valid_scored == (latest["score_status"] == "valid_scored")


def test_empty_authoritative_jsonl_does_not_revive_stale_task_view(tmp_path):
    spec = corpus(tmp_path)
    write_history(spec, [], [saved_record()])
    assert load_selected_task_records(load_run_bundle(tmp_path, spec.run_id)) == []
    assert inventory_corpus_spec(spec).status == "manifest_only"


@pytest.mark.parametrize(
    "payload",
    [
        saved_record(),
        [None, saved_record(), "ignored", {**saved_record(), "sample_index": 1}],
    ],
)
def test_legacy_task_views_preserve_all_dictionary_records(tmp_path, payload):
    spec = corpus(tmp_path)
    tasks = tmp_path / spec.run_id / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "task.json").write_text(json.dumps(payload))
    expected = [payload] if isinstance(payload, dict) else [payload[1], payload[3]]
    bundle = load_run_bundle(tmp_path, spec.run_id)
    assert bundle.task_records["task"] == expected
    assert load_selected_task_records(bundle) == latest_samples(expected)


@pytest.mark.parametrize(
    "latest",
    [
        saved_record(
            correct=None, score_status="provider_error", text="Latest failure"
        ),
        saved_record(correct=False, text="Latest changed answer"),
    ],
    ids=["provider-error", "changed-success"],
)
def test_behavior_report_events_and_inventory_share_selected_population(
    tmp_path, monkeypatch, latest
):
    spec = corpus(tmp_path)
    previous = saved_record()
    write_history(spec, [previous, latest], [previous])
    monkeypatch.setattr(
        behavior_insights, "load_insight_corpus_specs", lambda *args, **kwargs: [spec]
    )
    paths = behavior_insights.analyze(
        results_dir=tmp_path, output_dir=tmp_path / "report", include_hf_synced=False
    )
    inventory = json.loads(paths["corpus_inventory_json"].read_text())[0]
    with paths["action_events_csv"].open(newline="") as stream:
        events = list(csv.DictReader(stream))
    assert events
    assert {row["text_span"] for row in events} == {latest["trajectory"][0]["content"]}
    assert {row["score_status"] for row in events} == {latest["score_status"]}
    assert inventory["behavioral_correct"] == 0
    assert inventory["error_records"] == (latest["score_status"] == "provider_error")
