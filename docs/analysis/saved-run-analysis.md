# Analyze saved runs

Measure saved evaluation evidence offline: scores, resource usage and token
entropy by default, plus optional model-judged action and failure annotations.
Analysis never re-runs agents. To reopen and rescore a run, use the
[Python API](../getting-started/python-api.md#reopen-and-rescore).

## Reopen and measure

Obtain the candidate wheels using [installation](../getting-started/installation.md).

| Use | Install |
| --- | --- |
| Saved JSON measurements | base package |
| Figure exports | `analysis` extra |
| CLI commands | `analysis` and `cli` extras |

The [offline fixture](../getting-started/offline-quick-start.md) produces a saved
`local-example.jsonl` without model credentials.

```python
import alphadiana as ad
from alphadiana.results.artifacts import Artifacts

saved = Artifacts("/absolute/path/to/evaluation/local-example.jsonl")
report = ad.analyzer(saved)
measurement = report.compute()
# With the analysis extra, write figures to a new directory:
report.export("/absolute/new-analysis-export", formats=["svg"])
```

This reads saved evidence and makes no model requests. Keep the JSONL and its
referenced artifact tree together. The examples below reuse `ad` and `saved`.

## Extend analysis

- An `AnalysisPlugin` has a name and `measure(artifacts) -> Measurement`.
- A `Measurement` contains tables, declarative `Figure` objects and
  coverage/provenance. Renderers consume the tables separately, so adding a
  measurement cannot change execution or scoring.
- `TableAnalysis` accepts existing measurement tables with explicit source
  provenance.
- The default offline pipeline computes scores, resources and entropy without
  action labels; model-based action and failure plugins require explicit opt-in.

## Built-in measurements

Default analysis is offline and reads saved artifacts. It includes:

| Measurement | Tables and figures | Required evidence |
|---|---|---|
| Performance and reliability | Accuracy, empirical Pass@k and Avg@k | Scores, expected tasks and configured repeat count |
| Resource usage | Mean output tokens and elapsed seconds per observed attempt; cost per correct answer | Provider/native usage counters and elapsed time |
| Process entropy | Outcome-conditioned post-tool entropy with standard-error bands; log10 output length versus mean entropy | Observed top-K probabilities; request attribution for post-tool curves; measured usage for length |

**Pass@k and Avg@k.** Pass@k is the fraction of expected tasks with at least one
successful attempt; Avg@k averages successes over the configured k attempts per
task. Missing attempts and execution/scoring failures do not count as successes.
These are empirical run statistics, not a subsampling estimator. Three-task checks
demonstrate functionality, not benchmark rankings.

**Resources.** Means use only measured attempts; token and timing coverage are
reported separately. Missing usage is not a zero cost. See
[measured resource usage](#measured-resource-usage) for recovery from native logs.

**Post-tool entropy curve** (`EntropyAnalysis`):

- Position 1 is the first token of each request explicitly marked as following tool
  feedback. Direct inference has no post-tool curve, and sidecars without explicit
  request attribution cannot supply one.
- Geometric bins (ratio 2 by default) are plotted at their geometric midpoints on a
  logarithmic x-axis; each run/outcome/bin needs at least five observations.
- The y-axis is renormalized observed top-K entropy in nats, not full-vocabulary
  entropy. Values are token-weighted; bands show mean ± descriptive standard error,
  not confidence intervals (tokens are correlated).
- All bins, boundaries, token/call counts and suppressed-bin counts remain available.

**Length scatter.** Plots log10 **measured output tokens** (not the number of
captured probability records) against mean entropy over observed probability
records. A two-standard-deviation covariance ellipse is drawn only for groups with
at least ten samples; it is not a confidence region for the mean. Incomplete
capture stays visible in coverage.

The `RequestEntropy` plugin remains available with its distinct equal-call,
fixed-width-bin statistics.

## Optional model judgments

Install `pip install -e '.[judges]'` for model annotations and the `llm_judge` scorer.
Execution and analysis may use separate models, endpoints and credentials.
Configure the execution provider through `OPENAI_BASE_URL`, `OPENAI_API_KEY` and
`OPENAI_MODEL_NAME` (or an explicit agent `model`). For independent analysis:

```bash
export ANALYSIS_MODEL="your-judge-model"
export ANALYSIS_BASE_URL="https://your-judge-provider.example/v1"
export ANALYSIS_API_KEY="your-judge-api-key"
# Optional immutable revision for provenance:
export ANALYSIS_MODEL_VERSION="your-judge-revision"
```

```python
report = ad.analyzer(saved, judge=True)
report.export("figures/annotated-run")
```

This adds action and failure annotations to the default offline measurements.
The Analyzer creates and closes its judge clients for each computation, including
error paths. Responses are cached under `$XDG_CACHE_HOME/alphadiana/annotations`
(or `~/.cache/alphadiana/annotations`); override with `cache_dir=`.

### Judge endpoint resolution

Explicit analysis settings override environment defaults and enable annotations:

```python
report = ad.analyzer(saved, model="another-judge", base_url="https://judge.example/v1")
report.export("figures/another-judge")
```

Each field resolves independently, first match wins:

| Field | Resolution order |
| --- | --- |
| model | explicit `model` → `ANALYSIS_MODEL` → `OPENAI_MODEL` → `OPENAI_MODEL_NAME` → `JUDGE_MODEL` |
| base URL | explicit `base_url` → `ANALYSIS_BASE_URL` → `OPENAI_BASE_URL` → `JUDGE_API_BASE` |
| API key | explicit `api_key` → `ANALYSIS_API_KEY` → `OPENAI_API_KEY` |

- Set `ANALYSIS_API_KEY` when the analysis provider uses a different credential.
- Environment variables alone do not enable annotations: `ad.analyzer(saved)`
  stays offline.
- There is no built-in judge endpoint, model or credential; missing required values
  fail at construction.
- The scoring `llm_judge` is independent and ignores `ANALYSIS_*`; use its explicit
  `judge_model/api_base/api_key` settings for a separate grading provider.

### Explicit plugins

For custom taxonomies, provider options or individual plugins, use the plugin
interface. Supply either `plugins=` or Analyzer judge options; mixing them raises
rather than silently overriding plugin configuration. Caller-created plugins keep
their own lifecycle:

```python
from alphadiana.analysis.pipeline import ExecutionMetrics
from alphadiana.analysis.measurements import EntropyAnalysis
from alphadiana.analysis.actions.llm_annotations import ActionAnnotations
from alphadiana.analysis.failure_annotations import FailureAnnotations

execution = ExecutionMetrics()
entropy = EntropyAnalysis(bin_ratio=2, min_observations=5)
with ActionAnnotations(cache_dir="analysis-cache/actions") as actions:
    with FailureAnnotations(cache_dir="analysis-cache/failures") as failures:
        plugins = [execution, entropy, actions, failures]
        report = ad.analyzer(saved, plugins=plugins)
        report.export("figures/annotated-run")
```

### Action annotations

**Default method** (`llm-trajectory-actions-v1`, used by both
`ActionAnnotations(...)` and `ad.analyzer(saved, judge=True)`): the judge selects
semantic boundaries and labels over complete saved trajectories. The normal case
makes one judge request per trajectory, not one per action. No `action_targets`
artifact or rule-based split is required.

- **Labels.** The classifier reuses the definitions and operational rules of the
  canonical [human protocol](../../alphadiana/analysis/actions/action_prompt.md),
  including the priority Finalization > Tool Use > Verification > Reasoning >
  Planning > Understanding between functions actually evidenced by a span. It
  does not use keyword labels.
- **Boundaries.** The model chooses ranges inside logged text; Python validates
  ordered, complete, nonoverlapping Unicode source ranges. Logged calls stay
  indivisible; user/system messages and tool observations are context, not targets.
- **Records.** Reports save exact selected text, source pointers, offsets, trace
  hashes, action IDs, request digests and labels. The raw trace and result index
  are never rewritten.
- **Budget.** Defaults are a conservative 200,000-token input budget,
  262,144-token context and 16,384 output tokens. **Set `context_window` and
  `output_budget` to the judge's documented capacity** for a different model. The
  estimator uses UTF-8 bytes plus framing allowance, an upper bound for byte-based
  tokenizers rather than a measured provider token count.
- **Large inputs.** Requests are windowed only between logged source blocks, with
  context-only overlap. An indivisible source that does not fit fails explicitly;
  no text is truncated or divided by character rules.
- **Failures.** Malformed/incomplete model output fails the analysis instead of
  producing a partial action count or falling back to rules. Retry is explicit;
  valid cache entries are reused only for the exact source, prompt, model and
  settings.

Report schema v2 exposes the result as `annotated_actions`; the
`execution.actions`, `execution.action_composition` and
`execution.action_transitions` tables and figures are not produced. Offline
analysis without a judge still computes scores/resources/entropy but produces no
substitute action labels or action plots.

**Fixed-target human audit.** To reproduce the original human comparison,
explicitly select
`ActionAnnotations(protocol="human-protocol-v2", cache_dir="audit-cache")`. It
requires the trace-bound `action_targets` artifact with `schema_version: 1`,
`trace_sha256` and `items` containing the original `item_id`, `full_text`,
`context_text`, `following_text` and optional `sequence_index`. Do not resegment
the original human targets.

**Alternative methods.** Two other methods remain available and are never called
by the standard Analyzer pipeline. They are different measurements; compare their
outputs as such, not as replacements for the default.

- Character segmentation (`custom-spans-v1` in
  `analysis/actions/llm_annotations.py`) keeps a fixed character rule for
  boundaries, still uses a model for labels, and writes
  `legacy_custom_annotated_actions`. Use your own taxonomy and an independent
  output directory:

  ```python
  from alphadiana.analysis.actions.llm_annotations import ActionAnnotations

  with ActionAnnotations(
      protocol="custom-spans-v1",
      span_chars=4096,
      taxonomy=historical_taxonomy,
      model=judge_model,
      base_url=judge_base_url,
      api_key=judge_api_key,
      cache_dir="historical-character-cache",
  ) as method:
      result = method.measure([artifacts])
  ```

- Fully deterministic keyword labels: call
  `extract_action_event_rows(bundle, harness="directllm")` from
  `alphadiana.analysis.actions.keyword_baseline`, where `bundle` is a `RunBundle`
  loaded through `alphadiana.results.reader.load_run_bundle`.

**Calibration.** All action reports declare `calibration_inherited: false`.
Sharing six label names or classification rules does not transfer agreement
measured on different boundaries, models or data. The LLM segmentation needs its
own inspected pilot; the fixed-target agreement study does not validate it.

### Failure annotations

Failure annotations assign overlapping labels to unsuccessful or unscored traces.

- The default 17 categories cover task/interface, reasoning, tool interaction,
  verification and operational failures; custom taxonomies use
  `taxonomy={code: definition}`.
- Each positive label requires an exact quote from the supplied trace. A quote
  checks evidence presence, not whether the model's interpretation is correct.
- Percentages use successfully annotated eligible traces as the denominator and can
  sum above 100%. Missing traces are excluded and reported, never treated as
  negative labels.
- Oversized traces fail explicitly at `max_trace_chars`; they are not truncated.

Model labels require human sampling before scientific conclusions.

### Caches and response formats

- Persistent caches bind the endpoint, model/version, full evidence, prompt,
  generation settings and response format. They keep response ID/model and usage,
  but not the API key. Keep caches private if task traces contain private material.
- Malformed, unsupported or incomplete responses fail explicitly; cached answers are
  revalidated. A model ID alone is not an immutable weight revision.
- Providers default to JSON-object output. Pass `response_format` for a provider's
  structured-output schema and `extra_body` for explicit provider options. Schema
  enforcement does not replace validation or human review.
- Response shapes: action responses use a single `label` string; failure responses
  require a `labels` array of `{code, quote}` objects. The scoring judge requires an
  actual boolean `correct` and a string `rationale`; strings such as `"false"` are
  rejected.

Rescored artifacts refer to their original sidecars, so keep both directories when
reopening a derived score file. Binary attachments are verified by content hash.

## Readable figure labels

Run IDs remain evidence identifiers. A presentation plugin can use shorter labels
without renaming artifacts or changing measured values:

```python
from copy import deepcopy
from alphadiana.analysis.pipeline import ExecutionMetrics
from alphadiana.analysis.measurements import EntropyAnalysis

class DisplayLabels:
    def __init__(self, plugin, labels):
        self.plugin, self.name = plugin, plugin.name
        self.labels = dict(labels)

    def measure(self, artifacts):
        result = deepcopy(self.plugin.measure(artifacts))
        for rows in result.tables.values():
            for row in rows:
                original = row.get("run")
                if original not in self.labels:
                    continue
                row["run"] = self.labels[original]
                series = row.get("series")
                if isinstance(series, str) and series.startswith(original + " / "):
                    row["series"] = self.labels[original] + series[len(original):]
        result.coverage["display_labels"] = self.labels
        return result

names = {saved.path.stem: "OpenClaw"}
plugins = [
    DisplayLabels(ExecutionMetrics(), names),
    DisplayLabels(EntropyAnalysis(), names),
]
report = ad.analyzer(saved, plugins=plugins)
report.export("figures/readable-labels")
```

The label map accompanies the report. For a multi-run comparison, supply all
artifact objects and one label per run. Run file stems and display labels must be
distinct so different runs cannot be merged visually.

## Measured resource usage

Efficiency analysis prefers persisted output-token usage. When that summary is
missing, it can recover usage offline from retained native logs. Original result
records are never changed, and missing or unverified data stays unavailable:
partial sums are not presented as total task cost.

| Source | Recovery checks |
| --- | --- |
| OpenClaw v3 task session (when the gateway omits the usage summary) | The selected session must contain the task text, assistant message IDs must be unique, every assistant message must carry complete native usage, and native input/output/cache totals are checked before aggregation. Other sessions in the runtime directory (startup probes, unrelated sessions) are not summed. Each recovered sample records source path/hash, request count and native totals in `usage_provenance`. |
| OpenCode event stream | The saved prompt must contain the task, session identities must agree, and native step starts/finishes must pair completely. Output counts keep the native meaning; reasoning/cache fields are kept as provenance, not added to output. |

Native output counts and captured logprob counts are separate measurements.
Request attribution coverage applies only to observed probability records and does
not assert complete output-token capture.

**Custom usage schemas.** Supply callable extractors through
`ExecutionMetrics(usage_extractors=[...])` and
`EntropyAnalysis(usage_extractors=[...])`. An extractor receives
`(artifacts, record)` and returns `MeasuredUsage(output_tokens, provenance)`, or
`None` when its schema does not apply. An empty list uses only persisted usage.

**SWE-Agent and Terminus.** The native adapters accept `capture_logprobs: true` and
`top_logprobs` for OpenAI-compatible providers that return probabilities. Capture
defaults to off and observes requests around the upstream subprocess without
replacing its tool loop.

- Missing provider probabilities stay missing; observed top-K entropy is not
  full-distribution entropy.
- Terminus terminal-feedback attribution requires exact matches to saved native
  command observations; unmatched requests are not inferred from their user role.
- SWE-Agent's native text-token estimate is kept in metadata. Measured efficiency
  uses complete provider response usage collected with capture enabled; tool-call
  output is included according to provider counters. Incomplete usage, including
  when capture is disabled, is reported as missing.
