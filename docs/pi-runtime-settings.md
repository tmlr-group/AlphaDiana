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
For evaluation-only delivery recovery, callers may separately configure
`final_response_retries: 1` with an explicit `max_turns`. The default is zero;
integers from zero through two are supported. Only a normally stopped assistant
turn containing neither nonempty final text nor tool calls queues a corrective
user follow-up. It consumes the existing turn budget, never increases it, and
does not run after errors, aborted/truncated responses or the final allowed turn.
Reasoning is never converted into a final answer. The follow-up carries the
previous public working notes as context because Pi's
OpenAI converter otherwise omits reasoning-only assistant messages. These notes
are not treated as a submitted answer. If delivery remains empty,
the normal protocol rejection still applies. Enabled native training capture
and non-Pi harnesses cannot enable this recovery. The used retry count is
recorded in `response_json.final_response_delivery`.

Model/task-specific settings, tools, episode limits, evaluator and data splits
remain owned by the caller. This feature does not add persistent cross-episode
memory or change protected evaluation.

Validation uses constructed provider fixtures separately from live-model probes.
Run `pytest -q tests/test_pi_runtime_settings.py`; real SDK checks require
`ALPHAHEBE_TEST_NODE` and `ALPHAHEBE_TEST_PI_SDK` pointing to existing installations.

## Native Podman result delivery

Native task containers additionally spool protocol output using conmon's framed
file log in an unmounted host-only directory (0700, file 0600). If attach returns
malformed JSON, the host may recover those exact stdout records only after
verifying the same execution label/name, exited status, zero exit code and no
container restart. Partial conmon records are reassembled according to their
explicit P/F framing; arbitrary invalid JSON is never repaired. Incomplete logs,
wrong ownership, nonzero exit, missing answers and invalid finish reasons still
fail closed. Task-deadline exceptions do not enter this recovery path.

Recovered delivery is recorded in `response_json.transport_delivery`, with
`resampled: false`. This is a host-side transport repair, not an episode retry or
permission to accept reasoning as an answer. The native bridge bytes do not
change for this repair, so an existing image with those matching bridge/module
bytes remains valid. Protocol failures expose only the exception class, never
raw exception messages that could contain task data or credentials.
When a decoded native packet later fails validation, its redacted contents are
retained as partial error evidence with `answer: null`, not as a successful
evaluation. This preserves expensive terminal work for explicit reconciliation
without silently changing the failed execution's recorded outcome.
