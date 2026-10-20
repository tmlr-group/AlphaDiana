"""Pi JSONL delimiters must not split valid Unicode inside event strings."""

import json
from types import SimpleNamespace

import pytest

from alphadiana.harness._internal.deploy import bridge


def run_events(tmp_path, monkeypatch, stdout):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        bridge.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout=stdout, stderr=""),
    )
    return bridge.pi_run(
        {
            "config": {"model": "fixture", "api_base": "http://unused.invalid"},
            "problem": "fixture",
        }
    )


def event(text):
    return {
        "type": "message_end",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": text}],
            "stopReason": "stop",
            "usage": {"input": 3, "output": 2},
        },
    }


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
def test_pi_jsonl_preserves_unicode(tmp_path, monkeypatch, separator):
    events = [event("first"), event("left" + separator + "right")]
    stdout = "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n"
    result = run_events(tmp_path, monkeypatch, stdout)
    assert result["answer"] == "left" + separator + "right"
    assert result["response_json"]["native_events"] == events
    assert result["token_usage"] == {"prompt_tokens": 6, "completion_tokens": 4}


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
@pytest.mark.parametrize("trailing", [False, True])
def test_pi_jsonl_preserves_record_and_whitespace_handling(
    tmp_path, monkeypatch, ending, trailing
):
    stdout = ending.join(
        ["  ", json.dumps(event("first")), "\t", json.dumps(event("last"))]
    )
    if trailing:
        stdout += ending
    assert run_events(tmp_path, monkeypatch, stdout)["answer"] == "last"


def test_pi_jsonl_rejects_malformed_record(tmp_path, monkeypatch):
    stdout = json.dumps(event("first")) + "\n{invalid}\n"
    with pytest.raises(json.JSONDecodeError):
        run_events(tmp_path, monkeypatch, stdout)
