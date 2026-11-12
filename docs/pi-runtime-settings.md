# Explicit Pi runtime settings

Native Pi evaluation may opt into one `runtime_settings` policy. Omit this field
to preserve the existing fixed-output behavior. Build the native image from the
matching source: an old image cannot implement the new host configuration.

```json
{
  "context_window": 262144,
  "reasoning": "xhigh",
  "thinking_level_map": {"xhigh": "xhigh"},
  "runtime_settings": {
    "context_window": 262144,
    "output_budget": "remaining_context",
    "reasoning": "xhigh",
    "sampling": {"temperature": 0, "top_p": 1, "seed": 7},
    "compaction": {"enabled": true, "reserve_tokens": 32144, "keep_recent_tokens": 20000},
    "transient_retries": 3
  }
}
```

This fragment supplements the usual model, endpoint, runtime, image and task
configuration; it is not a complete benchmark recipe. It requires Pi 0.85.1 and
an OpenAI chat endpoint exposing vLLM-compatible `/tokenize` with `count` and
`max_model_len`. Provider model and server context must match the declared model.

Before each generation the pinned chat renderer counts the complete messages and
tools, then sets output capacity to `context_window - count`. Inputs are never
silently truncated. Both generation and native compaction send temperature,
top-p, request seed and chat-template thinking effort. Compaction keeps Pi's own
smaller summary cap when it fits; reserving 32,144 tokens is **not** a numeric
thinking-token budget. The runtime records effective request budgets in
`response_json.runtime_budgets`.

Pi's native compactor owns context summaries. Its model calls use the same policy
and provider retries are disabled; agent-level transient retries are bounded by
`transient_retries` and the enclosing task deadline. There is no episode rerun.
Configuration/context preparation failures abort the session and cannot publish
partial text as a valid answer.

Fixed `max_tokens`, numeric `thinking_budget`, a numeric thinking-budget mapping,
and enabled native training capture conflict with this mode and are rejected.
Training compaction and on-policy capture semantics are intentionally unchanged.
Model/task-specific settings, tools, episode limits, evaluator and data splits
remain owned by the caller. This feature does not add persistent cross-episode
memory or change protected evaluation.

Validation uses constructed provider fixtures separately from live-model probes.
Run `pytest -q tests/test_pi_runtime_settings.py`; real SDK checks require
`ALPHAHEBE_TEST_NODE` and `ALPHAHEBE_TEST_PI_SDK` pointing to existing installations.
