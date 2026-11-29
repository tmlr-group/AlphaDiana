import json

import pytest

from alphadiana.services.evaluation.data_loader import DataLoader


@pytest.mark.parametrize("value", [None, 0.0, 0.4, 1.0])
def test_continuous_saved_run_is_inspectable_without_binary_rates(tmp_path, value):
    contract = {"schema_version":1, "kind":"continuous", "primary_metric":"effect_quality"}
    row = {"task_id":"P53","sample_index":0,"predicted":{"gene":-1.0},
        "correct":None,"score":value,"score_contract":contract,
        "token_usage":{"prompt_tokens":10,"completion_tokens":2}}
    if value is not None:
        row["score_metadata"]={"score_contract":contract,"metrics":{"effect_quality":value}}
    (tmp_path/"bio.jsonl").write_text(json.dumps(row)+"\n")
    loader=DataLoader(tmp_path,tmp_path)
    summary=loader.list_runs()[0]
    assert summary.accuracy is None
    assert summary.accuracy_total is None
    assert summary.pass_at_k is None
    assert summary.avg_at_k is None
    assert summary.mean_score == value
    assert summary.per_category == {"default":None}
    assert summary.mean_wall_time_sec is None
    assert summary.score_contract == contract
    if value is not None:
        assert summary.benchmark_metrics["effect_quality"]["mean"] == value
    else:
        assert summary.benchmark_metrics == {}
    assert loader.get_run("bio").results[0].predicted == {"gene":-1.0}


def test_recorded_zero_duration_remains_zero(tmp_path):
    row={"task_id":"a","correct":True,"score":1.0,"wall_time_sec":0.0}
    (tmp_path/"binary.jsonl").write_text(json.dumps(row)+"\n")
    summary=DataLoader(tmp_path,tmp_path).list_runs()[0]
    assert summary.mean_wall_time_sec == 0.0
    assert summary.accuracy == 1.0


def test_partial_duration_coverage_is_not_a_complete_mean(tmp_path):
    rows=[{"task_id":"a","correct":True,"score":1.0,"wall_time_sec":2.0},
          {"task_id":"b","correct":False,"score":0.0}]
    (tmp_path/"partial.jsonl").write_text("".join(json.dumps(row)+"\n" for row in rows))
    assert DataLoader(tmp_path,tmp_path).list_runs()[0].mean_wall_time_sec is None
