# Explicit Pi runtime settings

Native Pi evaluation may opt into one `runtime_settings` policy: output capacity
follows the remaining context, sampling is fixed per request, and Pi's native
compactor manages long sessions. Omit the field to keep the fixed-output behavior.

## Example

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
configuration; it is not a complete benchmark recipe. Model/task settings, tools,
episode limits, evaluator and data splits remain owned by the caller. The policy
adds no persistent cross-episode memory and does not change protected evaluation.

## Requirements

- Pi 1.5.0 (the native SDK is pinned; `pi_version` is not a `runtime_settings` field).
- An OpenAI chat endpoint exposing vLLM-compatible `/tokenize` with `count` and
  `max_model_len`. Provider model and server context must match the declared model.
- A native image built from the matching source. The policy needs matching bridge
  and `pi_runtime.mjs` image resources; an old image cannot implement it, and
  changing the Python provider pin alone does not update an existing container.

## Fields

| Field | Rule |
| --- | --- |
| `context_window` | Positive integer; must equal the model's `context_window`. |
| `output_budget` | Must be `"remaining_context"`. |
| `reasoning` | `low`, `medium`, `high` or `xhigh`; must equal the model's `reasoning`. |
| `sampling` | Requires `temperature` (0–2), `top_p` (>0–1) and non-negative integer `seed`; optional `top_k` (integer 1–1000, the same range as fixed-output `sampling_params.top_k`). No other keys. |
| `compaction` | Exactly `enabled` (boolean), `reserve_tokens` and `keep_recent_tokens` (positive integers); `reserve_tokens + keep_recent_tokens` must be below `context_window`. |
| `transient_retries` | Integer 0–10; model-call retries only. |
| `tokenize_retries` | Optional integer 0–10 (default 2 extra attempts; 0 disables tokenizer retries). |
| `tokenize_timeout_s` | Optional positive seconds per tokenizer attempt (default 60). |

Rejected combinations:

- `sampling_params` together with `runtime_settings` (two sampling authorities);
  keep every dynamic sampling field inside the one `sampling` object.
- A fixed `max_tokens`, a numeric `thinking_budget`, or a numeric thinking-budget
  mapping (`model_compat.thinkingTokenBudgetField`).
- Enabled native training capture. Training compaction and on-policy capture
  semantics are intentionally unchanged.

## Behavior

**Output budget.** Before each generation the pinned chat renderer counts the
complete messages and tools, then sets output capacity to `context_window - count`.
Inputs are never silently truncated. The effective request budgets are recorded
in `response_json.runtime_budgets`.

**Solver token notice.** Each generation request appends a temporary user message
showing the context window, input-token count and remaining context **before the
notice**. The notice explains that reasoning and answer tokens share that space
and that there is no separate cumulative solve output-token cap. A second
tokenization includes the notice before computing the enforced output allowance;
the allowance is therefore slightly smaller than the displayed pre-notice space.
The notice is rebuilt from the current input after tool use and compaction, does
not accumulate in Pi's saved conversation, and is not added to compaction prompts.
Existing model, tool, turn, sampling and compaction limits are unchanged.

**Sampling.** Generation and native compaction requests both carry temperature,
top-p, request seed, optional top-k and chat-template thinking effort. Omitting
`top_k` leaves the payload unchanged; no value is inserted. When set, the budget
record includes it.

**Compaction.** Pi's native compactor owns context summaries and uses the same
request policy. Pi sizes summaries from the model's output limit, and compaction
output is also capped at the remaining context. `reserve_tokens` only sets when
compaction starts; it is **not** a numeric thinking-token budget.

**Model-call retries.** Provider retries are disabled. Agent-level transient
retries are bounded by `transient_retries` and the enclosing task deadline; there
is no episode rerun. After a transient generation failure Pi retries the
incomplete model turn without repeating a tool that already ran. Failed stream
text and unexecuted tool calls stay in raw native events, not in the completed
dialogue supplied to evaluators or optimizers.

**Tokenizer retries.** Generation calls `/tokenize` before and after adding its
token notice; compaction calls it once. Each count has the same retry policy:

- Retries cover only transient connection failures, HTTP 408/429/500/502/503/504
  and an attempt that exceeds `tokenize_timeout_s`.
- A server `Retry-After` above 60 seconds stops the request instead of retrying early.
- Cancellation stops a pending tokenizer request or its retry wait and is never retried.
- Tokenizer attempts do not consume assistant turns.
- `runtime_budgets[].tokenize_attempts` records the total attempts across the
  counts for each successfully prepared request.

**Failures.** Configuration or context-preparation failures abort the session and
cannot publish partial text as a valid answer.

## Final-response delivery recovery

For evaluation only, a Pi run may set `final_response_retries` (integer 0–2,
default 0) together with an explicit `max_turns`. It is independent of
`runtime_settings`.

- Only a normally stopped assistant turn with neither nonempty final text nor tool
  calls queues a corrective user follow-up.
- The follow-up consumes the existing turn budget, never increases it, and does not
  run after errors, aborted/truncated responses or on the final allowed turn.
- Reasoning is never converted into a final answer. The follow-up carries the
  previous public working notes as context (Pi's OpenAI converter otherwise omits
  reasoning-only assistant messages); these notes are not a submitted answer.
- If delivery remains empty, the normal protocol rejection still applies.
- Non-Pi harnesses and enabled native training capture cannot enable it.
- The used retry count is recorded in `response_json.final_response_delivery`.

The separate host-side transport repair described in
[native response delivery](native-response-delivery.md) also stays in place. It
does not resample or weaken final-answer, container-state or protected-evaluation
checks.

## Tests

Constructed provider fixtures are kept separate from live-model probes:

```bash
pytest -q tests/unit/harness/test_pi_runtime_settings.py
```

Real SDK checks additionally require `ALPHAHEBE_TEST_NODE` and
`ALPHAHEBE_TEST_PI_SDK` pointing to existing installations.
