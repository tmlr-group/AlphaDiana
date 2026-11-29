"""Native cost accounting preserves cache semantics and missing evidence."""

from alphadiana.harness.opencode.usage import extract_usage


def event(part_id, input_tokens=6, output=2, reasoning=1, cache_read=3):
    return {
        "type": "step_finish",
        "part": {
            "id": part_id,
            "sessionID": "session",
            "messageID": "message",
            "tokens": {
                "input": input_tokens,
                "output": output,
                "reasoning": reasoning,
                "cache": {"read": cache_read, "write": 0},
                "total": input_tokens + cache_read + output,
            },
        },
    }


def test_usage_sums_distinct_native_steps_and_deduplicates_events():
    first = event("first")
    usage, metadata = extract_usage([first, event("second", output=4), first])
    assert usage == {
        "prompt_tokens": 18,
        "completion_tokens": 6,
        "total_tokens": 24,
        "reasoning_tokens": 2,
        "cache_read_tokens": 6,
        "cache_write_tokens": 0,
        "uncached_prompt_tokens": 12,
    }
    assert metadata["opencode_usage_steps"] == 2
    assert metadata["opencode_usage_status"] == "observed"


def test_unreported_or_conflicting_usage_is_not_invented_zero_cost():
    assert extract_usage([])[0] == {}
    assert extract_usage([])[1]["opencode_usage_status"] == "unavailable"
    assert extract_usage([event("same"), event("same", output=8)])[0] == {}
    assert extract_usage([event("bad", input_tokens=True)])[0] == {}
    usage, metadata = extract_usage(
        [event("valid"), {"type": "step_finish", "part": {}}]
    )
    assert usage["completion_tokens"] == 2
    assert metadata["opencode_usage_status"] == "partial"
