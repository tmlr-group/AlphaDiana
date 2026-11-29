"""Observed OpenCode step usage, including explicit cache accounting."""


def extract_usage(events):
    """Sum emitted step-finish counters; never infer missing counts from text."""
    totals = dict(input=0, output=0, reasoning=0, cache_read=0, cache_write=0)
    seen = {}
    observed = 0
    invalid = 0
    native_totals = []
    for event in events:
        if event.get("type") != "step_finish":
            continue
        part = event.get("part")
        if not isinstance(part, dict):
            invalid += 1
            continue
        tokens = part.get("tokens")
        if not isinstance(tokens, dict) or not isinstance(tokens.get("cache"), dict):
            invalid += 1
            continue
        counters = {key: tokens.get(key) for key in ("input", "output", "reasoning")}
        counters.update(
            cache_read=tokens["cache"].get("read"),
            cache_write=tokens["cache"].get("write"),
        )
        if any(type(value) is not int or value < 0 for value in counters.values()):
            invalid += 1
            continue
        identity = (part.get("sessionID"), part.get("messageID"), part.get("id"))
        if all(isinstance(value, str) and value for value in identity):
            if identity in seen:
                if seen[identity] != counters:
                    return {}, {"opencode_usage_status": "conflicting_step_counters"}
                continue
            seen[identity] = counters
        observed += 1
        for key, value in counters.items():
            totals[key] += value
        total = tokens.get("total")
        if type(total) is int and total >= 0:
            native_totals.append(total)
    metadata = {
        "opencode_usage_source": "native_step_finish",
        "opencode_usage_status": "partial"
        if invalid
        else ("observed" if observed else "unavailable"),
        "opencode_usage_steps": observed,
        "opencode_usage_invalid_steps": invalid,
        "opencode_usage_scope": "emitted completed native steps; interrupted or unreported provider work is unmeasured",
        "opencode_usage_semantics": "prompt_tokens=input+cache.read+cache.write; completion_tokens=output; reasoning is separate and is not added again",
    }
    if not observed:
        return {}, metadata
    usage = {
        "prompt_tokens": totals["input"] + totals["cache_read"] + totals["cache_write"],
        "completion_tokens": totals["output"],
        "reasoning_tokens": totals["reasoning"],
        "cache_read_tokens": totals["cache_read"],
        "cache_write_tokens": totals["cache_write"],
        "uncached_prompt_tokens": totals["input"],
    }
    if len(native_totals) == observed:
        usage["total_tokens"] = sum(native_totals)
    else:
        metadata["opencode_total_tokens_status"] = "unavailable"
    return usage, metadata
