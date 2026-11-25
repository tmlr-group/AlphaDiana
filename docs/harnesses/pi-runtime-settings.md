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
    "sampling": {"temperature": 0, "top_p": 1, "seed": 7, "top_k": 20},
    "compaction": {"enabled": true, "reserve_tokens": 32144, "keep_recent_tokens": 20000},
    "transient_retries": 3
  }
}
```

This fragment supplements the usual model, endpoint, runtime, image and task
configuration; it is not a complete benchmark recipe. It requires Pi 1.5.0 and
an OpenAI chat endpoint exposing vLLM-compatible `/tokenize` with `count` and
`max_model_len`. Provider model and server context must match the declared model.

Before each generation the pinned chat renderer counts the complete messages and
tools, then sets output capacity to `context_window - count`. Inputs are never
silently truncated. Both generation and native compaction send temperature,
top-p, request seed, optional top-k and chat-template thinking effort. Pi sizes
summaries from the model's output limit, and compaction output is likewise capped at the
remaining context. Reserving 32,144 tokens only sets when compaction starts; it
is **not** a numeric thinking-token budget. The runtime records effective
request budgets in `response_json.runtime_budgets`.

`runtime_settings.sampling.top_k` is optional and must be an integer from 1 to
1000, matching the existing fixed-output `sampling_params.top_k` range. Omitting
it preserves the existing payload; no top-k value is inserted. When set, both
generation and compaction requests carry the value, and the runtime budget
record includes it. Keep all dynamic sampling fields inside this one `sampling`
object: `sampling_params` and `runtime_settings` remain mutually exclusive.
`pi_version` is not a `runtime_settings` field; the native SDK is pinned to 1.5.0.

Pi's native compactor owns context summaries. Its model calls use the same policy
and provider retries are disabled; agent-level transient retries are bounded by
`transient_retries` and the enclosing task deadline. There is no episode rerun.
Configuration/context preparation failures abort the session and cannot publish
partial text as a valid answer.
Before each generation or compaction request, `/tokenize` allows two additional
attempts by default. Set `runtime_settings.tokenize_retries` to a value from
0 to 10 to override that limit (0 disables tokenizer retries). This is separate
from `transient_retries`, which controls only model-call retries. Tokenizer
attempts do not consume assistant turns. Only transient connection failures, HTTP
408/429/500/502/503/504 and an attempt that exceeds its timeout are retried. Each
attempt times out after the optional `runtime_settings.tokenize_timeout_s`
(default 60 seconds). Cancellation stops a pending tokenizer request or its retry
wait and is never retried. A server `Retry-After` above 60 seconds stops that
request instead of retrying early. `runtime_budgets[].tokenize_attempts` records
the number of tokenizer attempts for a successfully prepared request.
After a transient generation failure, Pi retries the incomplete model turn
without repeating a tool that already ran. Failed stream text and unexecuted
tool calls stay in raw native events, not the completed dialogue supplied to
evaluators or optimizers.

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
Run `pytest -q tests/unit/harness/test_pi_runtime_settings.py`; real SDK checks require
`ALPHAHEBE_TEST_NODE` and `ALPHAHEBE_TEST_PI_SDK` pointing to existing installations.

## Native Podman result delivery

The independently guarded host-side transport repair from #231 remains in place;
see [native response delivery](native-response-delivery.md). It does not resample
or weaken final-answer, container-state or protected-evaluation checks. This
runtime policy requires matching bridge and `pi_runtime.mjs` image resources;
changing the Python provider pin alone does not update an existing container.


## Top-k compatibility verification

The optional top-k change in `e64940f6` was checked on Python 3.13.5, Node
22.22.0 and Pi 1.5.0 with constructed local provider responses. Local regression
cases covered the public host validator and container bridge, omitted top-k,
integer boundaries, invalid types and values, unknown fields and conflicting
sampling authorities. Actual SDK generation and native compaction requests both
carried `top_k: 20`; dynamic output budgets remained unchanged.

The focused regression run passed 121 cases; 10 Linux/GNU-timeout-dependent
cases were skipped on macOS. After publication, the unchanged runtime-settings,
context-window and packaged-resource suites passed 62 cases. These checks do
not claim a rebuilt Podman image or live-model evaluation. Deploy a matching
host package and rebuilt native image before using top-k in dynamic settings;
updating a consumer dependency pin alone does not replace the image's bridge.
