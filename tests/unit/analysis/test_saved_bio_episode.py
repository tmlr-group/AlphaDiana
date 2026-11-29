"""Retained originals feed the same native evidence owner without inference."""

import builtins
import hashlib
import json

import pytest

from alphadiana.analysis.export import export_report
from alphadiana.results.bio.observations import inspect_bio_trace
from alphadiana.results.bio.saved_episode import read_saved_episode

IDENTITY = {
    "task_id": "task",
    "sample_index": 0,
    "attempt_id": "attempt",
    "execution_id": "execution",
}


def test_structured_report_export_needs_no_plotting_runtime(tmp_path, monkeypatch):
    original = builtins.__import__

    def without_matplotlib(name, *args, **kwargs):
        if name.split(".")[0] == "matplotlib":
            raise AssertionError("Structured export must not import plotting")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_matplotlib)
    report = {
        "analyses": {
            "delivered_observations": {"tables": {"reports": []}, "figures": []}
        }
    }
    receipt = export_report(report, tmp_path / "export", formats=("svg",))
    assert receipt == {"files": [], "skipped": [], "report": "report.json"}
    assert json.loads((tmp_path / "export/report.json").read_text()) == report


def episode(root):
    messages = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call-a",
                    "function": {"name": "query", "arguments": '{"limit":1}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call-a", "content": "abcdef"},
        {"role": "assistant", "content": "same"},
        {"role": "assistant", "content": "same"},
    ]
    pages = [
        {
            "observation_page": "abc",
            "offset": 0,
            "total_characters": 6,
            "complete": False,
            "recall": {"tool": "recall", "arguments": {"offset": 3}},
        },
        {
            "observation_page": "cdef",
            "offset": 2,
            "total_characters": 6,
            "complete": True,
        },
    ]
    data = {
        "messages.json": messages,
        "scores.json": {"a": -1, "b": 0},
        "controller.json": {"status": "completed"},
        "timing.json": {"episode_seconds": 12},
        "model-input.json": {"task": {"task": "Public task"}},
    }
    for i, mi in enumerate([0, 2, 3]):
        request = (
            []
            if not i
            else [
                {
                    "role": "tool",
                    "tool_call_id": "call-a",
                    "content": json.dumps(pages[i - 1]),
                }
            ]
        )
        data[f"request-{i}.json"] = {"messages": request}
        data[f"response-{i}.json"] = {
            "choices": [{"message": messages[mi]}],
            "usage": {"total_tokens": 10},
        }
        data[f"request-outcome-{i}.json"] = {
            "sent": True,
            "settled": True,
            "elapsed_seconds": i,
        }
    for name, value in data.items():
        (root / name).write_text(json.dumps(value))
    return {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in data
    }


def test_originals_verify_identity_hashes_pages_and_repeated_outputs(tmp_path):
    expected = episode(tmp_path)
    loaded = read_saved_episode(tmp_path, identity=IDENTITY, expected_sha256=expected)
    report = inspect_bio_trace(
        loaded["evidence"]["saved_provider_trace"], loaded["record"]["predicted"]
    )
    assert set(loaded["inventory"]) == set(expected)
    assert report["model_calls"] == 3 and report["tool_calls"] == 1
    assert report["negative_effects"] == report["zero_effects"] == 1
    tool = report["tools"][0]
    assert tool["produced_pointer"] == "messages.json#/1/content"
    assert tool["supplied_coverage"] == {
        "basis": "union_of_saved_native_slices",
        "verified_characters": 6,
        "complete": True,
    }
    assert tool["supplied"][0]["projection"]["advertised_complete"] is False
    assert tool["supplied"][1]["pointer"] == "request-2.json#/messages/0/content"
    assert report["timing"]["request_elapsed_sum_seconds"] == 3
    assert report["materialization"]["lineage"] == "unknown"


@pytest.mark.parametrize("failure", ["digest", "response", "extra", "symlink"])
def test_unverified_originals_never_become_admitted_evidence(tmp_path, failure):
    expected = episode(tmp_path)
    if failure == "digest":
        expected["scores.json"] = "0" * 64
    elif failure == "response":
        p = tmp_path / "response-0.json"
        p.write_text('{"choices":[{"message":{"role":"assistant","content":"other"}}]}')
        expected["response-0.json"] = hashlib.sha256(p.read_bytes()).hexdigest()
    elif failure == "extra":
        expected["request-99.json"] = "1" * 64
    else:
        p = tmp_path / "scores.json"
        p.rename(tmp_path / "outside.json")
        p.symlink_to(tmp_path / "outside.json")
    with pytest.raises((ValueError, OSError)):
        read_saved_episode(tmp_path, identity=IDENTITY, expected_sha256=expected)


def test_advertised_page_or_missing_return_does_not_claim_complete_context(tmp_path):
    episode(tmp_path)
    loaded = read_saved_episode(tmp_path, identity=IDENTITY)
    trace = loaded["evidence"]["saved_provider_trace"]
    trace["exchanges"][1]["request"]["messages"][0]["content"] = json.dumps(
        {
            "observation_page": "WRONG",
            "offset": 0,
            "total_characters": 6,
            "complete": True,
        }
    )
    trace["exchanges"][2]["request"]["messages"] = []
    report = inspect_bio_trace(trace, loaded["record"]["predicted"])
    assert report["tools"][0]["supplied_coverage"]["complete"] is None
    assert (
        report["tools"][0]["supplied"][0]["projection"]["matches_native_slice"] is False
    )


def test_state_sampling_report_is_identical_after_json_export(tmp_path):
    episode(tmp_path)
    loaded = read_saved_episode(tmp_path, identity=IDENTITY)
    trace = loaded["evidence"]["saved_provider_trace"]
    function = trace["messages"][0]["tool_calls"][0]["function"]
    function.update(name="state_predict", arguments='{"candidate_ids":["a"]}')
    trace["messages"][1]["content"] = json.dumps(
        {
            "stdout_json": {
                "result": {
                    "allocation": {"candidate_cells": 64},
                    "execution_receipt": {"duration_ms": 9},
                    "cumulative_evidence": {
                        "keys": ["a", "b"],
                        "columns": {
                            "effect_mean": {"values": [-1, 0]},
                            "sampled_cells": {"values": [128, 64]},
                        },
                    },
                }
            }
        }
    )
    report = inspect_bio_trace(trace, loaded["record"]["predicted"])
    assert report["state_summary"]["sampled_cell_counts"] == {"128": 1, "64": 1}
    assert json.loads(json.dumps(report)) == report


@pytest.mark.parametrize("verbatim", [True, False])
def test_recall_production_and_actual_supplied_context_remain_distinct(
    tmp_path, verbatim
):
    episode(tmp_path)
    loaded = read_saved_episode(tmp_path, identity=IDENTITY)
    trace = loaded["evidence"]["saved_provider_trace"]
    recall = {
        "call_id": "call-a",
        "sha256": hashlib.sha256(b"abcdef").hexdigest(),
        "offset": 3,
        "next_offset": 6,
        "total_characters": 6,
        "text": "def",
    }
    raw = json.dumps(recall)
    trace["messages"][2]["tool_calls"] = [
        {
            "id": "recall-a",
            "function": {
                "name": "evidence_recall",
                "arguments": '{"call_id":"call-a","offset":3,"length":3}',
            },
        }
    ]
    trace["messages"].insert(
        3, {"role": "tool", "tool_call_id": "recall-a", "content": raw}
    )
    trace["exchanges"][2]["message_index"] = 4
    page = trace["exchanges"][1]["request"]["messages"][0]
    trace["exchanges"][2]["request"]["messages"] = [
        page,
        {
            "role": "tool",
            "tool_call_id": "recall-a",
            "content": raw
            if verbatim
            else json.dumps(
                {
                    "observation_page": raw[:10],
                    "offset": 0,
                    "total_characters": len(raw),
                    "complete": False,
                }
            ),
        },
    ]
    report = inspect_bio_trace(trace, loaded["record"]["predicted"])
    tool = report["tools"][0]
    assert tool["recalls"][0]["source_verified"] is True
    assert tool["recalls"][0]["whole_recalled_text_supplied"] is verbatim
    assert tool["supplied_coverage"]["verified_characters"] == (6 if verbatim else 3)
    assert tool["supplied_coverage"]["complete"] is verbatim


def test_canonical_json_pages_are_verified_as_a_distinct_representation(tmp_path):
    episode(tmp_path)
    loaded = read_saved_episode(tmp_path, identity=IDENTITY)
    trace = loaded["evidence"]["saved_provider_trace"]
    native = json.dumps({"z": 1, "a": "abcdef"})
    compact = json.dumps(json.loads(native), sort_keys=True, separators=(",", ":"))
    trace["messages"][1]["content"] = native
    page = json.dumps(
        {
            "observation_page": compact[:6],
            "offset": 0,
            "total_characters": len(compact),
            "complete": False,
        }
    )
    for exchange in trace["exchanges"][1:]:
        exchange["request"]["messages"][0]["content"] = page
    report = inspect_bio_trace(trace, loaded["record"]["predicted"])
    tool = report["tools"][0]
    assert tool["native_characters"] == len(native)
    assert tool["supplied_coverage"]["verified_characters"] == 6
    assert tool["supplied_coverage"]["representation_characters"] == len(compact)
    assert tool["supplied_coverage"]["basis"] == "union_of_sorted_compact_json_slices"
    assert tool["supplied"][0]["projection"]["matches_native_slice"] is False
    assert tool["supplied"][0]["projection"]["matches_canonical_json_slice"] is True
