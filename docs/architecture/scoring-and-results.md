# Scoring & Results

Scoring, persistence, and reporting are separate stages. A scorer converts an `AgentResponse` into a `ScoreResult`; `ResultStore` persists the task/sample record and artifacts; `ReportGenerator` aggregates only records that satisfy the current validity rules.

## Scorers

Generic scorer keys are `exact_match`, `numeric`, `math_verify`, and `llm_judge`. Benchmark-specific keys are:

| Key | Contract |
| --- | --- |
| `imo_verify` | IMO AnswerBench verifier; `math_verify` is rejected for this benchmark |
| `swe_bench` | Official SWE-bench evaluation adapter |
| `terminal_bench2` | Binary score from an actually observed verifier reward |
| `native_episode` | Native simulator success for `liberopro` and `robocasa` episodes; an episode that did not complete stays unscored |

Scorers do not share one universal no-answer rationale. Benchmark adapters may interpret missing patches, rewards, verifier output, or official artifacts differently. The universal status is the top-level `score_status`, not benchmark-specific supporting fields.

## Result layout

For a run ID, the store maintains a run manifest, JSONL records, task JSON files, reports, and optional artifact directories. Exact optional files depend on the harness, but the stable reading rules are:

- each JSONL outcome names a `(task_id, sample_index)` and tracked outcomes also carry attempt attribution; multiple attempts can remain in the append-only history;
- `tasks/<task>.json` is a sample list even when `num_samples=1`, so read `data[0]` for the first sample;
- large or structured observations are referenced through artifact paths rather than forced into one record;
- the manifest records expected task/sample counts and task metadata for strict reporting.

Task records include response content, `score`, `correct`, rationale, `score_status`, trajectories, timings, token usage, harness metadata, scorer metadata, and any error record. Benchmark-only fields such as verifier reward or patch data are supporting evidence.

JSONL is the canonical completed-outcome source; task JSON and summaries are
derived views. If a derived task view fails after the canonical append, the
workflow reports that persistence failure without redispatching the subject.
Unknown admitted attempts refuse resume rather than guessing a terminal result.
See [result authority](../refactor/issue-139-result-authority.md) and
[attempt authority](../refactor/issue-139-attempt-authority.md).

## Logprob sidecars

`ResultStore.write_logprob_sidecars()` understands two metadata fields:

- `logprob_records`: raw float records, written under `logprobs/`; when present, the store can derive an Int16 compact sidecar;
- `logprob_int16_records`: already-quantized records, written directly under `logprobs_int16/`.

The stable artifact references are `logprobs_float` and `logprobs_int16`, when those files exist.

DirectLLM preserves raw float observations in `logprob_records` for both
`logprobs_format` settings. ResultStore owns compact conversion, so captured
records can produce raw and Int16 sidecars without double quantization. See
[Main review corrections](../validation/main-review-fixes.md) for the repair and
regression scope. Existing damaged historical sidecars remain unchanged.

## Redaction and sharing

Persistence applies best-effort redaction:

- values under keys resembling API keys, tokens, authorization, passwords, or secrets are replaced;
- common environment-assignment and Authorization-header patterns are redacted inside strings;
- several runtime/controller metadata paths apply similar recursive filtering.

This is defense in depth, not a guarantee that a result bundle is safe to publish. It cannot reliably detect arbitrary credentials, secrets embedded in prompts, private source text, unconventional token formats, or every provider payload. Before uploading a bundle, run a secret scanner and manually review at least command history, prompts, `workspace_file_contents`, provider request/response payloads, logs, and failure artifacts.

## `score_status` validity

`infer_score_status()` in `alphadiana/results/status.py` is the canonical classifier. `valid_scored` requires normal score fields and no disqualifying failure evidence. Common invalid statuses include `unscored`, `preserved_failure`, `no_answer`, `agent_empty_output`, `agent_error`, `provider_error`, `runtime_error`, `verifier_error`, and `scorer_error`.

Some scorer adapters retain a numeric fallback when the evaluator throws and
record the exception in `score_metadata.error`. That row is `verifier_error`
for ALE-Bench or EvoX and `scorer_error` otherwise, regardless of a stored
`score_status: valid_scored`. It is excluded from completed-score aggregates
and must not be used as a negative training reward. The raw fallback remains
available for diagnosis. An official judge's candidate failure, such as
ALE `COMPILATION_ERROR` without an evaluator exception, remains a measured
candidate result. ALE `INTERNAL_ERROR` is a judge failure and remains
`verifier_error` even when the adapter supplies a finite fallback. Legacy
timeout normalization never overrides evaluator-error evidence.

For EvoX, numeric `score_metadata.metrics.error` is a pinned SkyDiscover
machinery-failure sentinel and is disqualifying. A textual evaluator-returned
error is instead a candidate verdict (invalid output, candidate timeout, or
invalid Python). The companion Hebe scorer retains the message in
`score_metadata.candidate_error`, returns `correct=False` and the finite upstream
score or configured failure score, and reserves typed `verifier_error` for
machinery/protocol/cleanup failures. Genuine low scores stay valid.

Historical `artifact_keys` containing `traceback`, `exit_code`, or `raw_output`
retain explicit machinery-failure evidence even when artifact values were lost.
These records are `verifier_error`, matching the companion Hebe scorer, even if
they stored a numeric fallback and `score_status: valid_scored`. They also cannot
be normalized into legacy timeout-zero scores.

By contrast, `error` / `status` key names alone cannot distinguish a returned
candidate verdict from a wrapper protocol error: those keys do not invalidate
a score on their own. Rerun such ambiguous historical records when attribution
is required; do not invent a verdict from a missing message. An upstream
evaluator that catches an internal fault as a candidate verdict is not
distinguishable at this boundary.

### Timeout completion

Supported harness timeouts can be valid scored-zero samples. DirectLLM, OpenCode, OpenClaw, and ZeroClaw attach harness-specific timeout metadata and return `finish_reason: timeout`; the score is zero and the checkpoint treats the sample as complete.

For new rows, `score_status_source: recorded` means the result store classified
the current outcome. Diagnostic retry logs never turn a recorded failure into a
score. A native harness protocol or infrastructure exception remains unscored
even if earlier provider requests timed out.

Old error rows with explicit timeout evidence are normalized on load to `score=0`, `correct=false`, `finish_reason=timeout`, and `valid_scored`. The normalizer deliberately excludes provider/control-plane failures, context overflow, heartbeat/session taint, and other non-timeout evidence.

### TerminalBench 2

For `terminal_bench2`, ordinary score fields are not sufficient. `verifier_status: ok` must include an observed reward. `verifier_status: skipped_duplicate` is valid only when `verifier_reward_observed=true`, an actual reward value is present, and normal score fields exist. Missing reward evidence remains verifier-invalid and rerunnable.

## Reports

`RunSummary` includes expected/written sample counts, valid and invalid counts, errors, missing samples/tasks, accuracy, mean score, mean wall time, total tokens, Pass@k, Avg@k, and per-category variants. `k` is the configured `num_samples`; the engine does not assign benchmark-specific values.

Strict reporting compares the manifest's expected samples with written valid/invalid records and can fail the command when required samples are missing or inconsistent.

## Observational evaluation metrics

Top-level `metrics` are post-run observations, not scorers. The runner first
creates the authoritative `ScoreResult`, then invokes each metric with deep
copies of the task, response, and score. Results are persisted under
`evaluation_metrics`; plugin exceptions are persisted under
`evaluation_metric_errors` and do not alter the primary score.

Reports and dashboard summaries aggregate numeric observation values
separately as count, mean, minimum, maximum, and unit. This aggregation includes
any record that contains the metric, independently of score validity. Use the
canonical `score_status` fields for benchmark accuracy and the observational
section only for behavioral analysis.

## Reading results safely

1. Load the run manifest and task JSON/JSONL records.
2. Use `infer_score_status`, not the presence of a numeric field alone.
3. Confirm the scorer name matches the run being analyzed.
4. Inspect task-level error, trajectory, and artifacts for abnormal rows.
5. For benchmark-specific claims, inspect the matching verifier, patch, or reward evidence.

## Related pages

- [Engine & Runner](./engine-and-runner.md)
- [Observability & Proxies](./observability.md)
- [Registries](./registries.md)
