# Analyze saved runs

Reopen and rescore through the [Python API](../getting-started/python-api.md#reopen-and-rescore).
The following measurements and extensions operate on saved evidence.

## Reopen and measure

Obtain the candidate wheels using [installation](../getting-started/installation.md).
Saved JSON measurements use the base package. Figure exports require the
`analysis` extra; CLI commands also require `cli`. The
[offline fixture](../getting-started/offline-quick-start.md) produces a saved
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

An `AnalysisPlugin` has a name and `measure(artifacts) -> Measurement`. A measurement
contains tables, declarative `Figure` objects, and coverage/provenance. Renderers
consume those tables separately, so adding a measurement cannot change execution
or scoring. `TableAnalysis` accepts existing measurement tables with explicit
source provenance. Model-based action and failure plugins require explicit opt-in. The default
offline pipeline computes scores, resources, and entropy without action labels.


## Built-in measurements

Default analysis is offline and reads saved artifacts. It includes:

| Measurement | Tables and figures | Required evidence |
|---|---|---|
| Performance and reliability | Accuracy, empirical Pass@k and Avg@k | Scores, expected tasks and configured repeat count |
| Resource usage | Mean output tokens and elapsed seconds per observed attempt; cost per correct answer | Provider/native usage counters and elapsed time |
| Process entropy | Outcome-conditioned post-tool entropy with standard-error bands; log10 output length versus mean entropy | Observed top-K probabilities; request attribution for post-tool curves; measured usage for length |

Pass@k is the fraction of expected tasks with at least one successful attempt;
Avg@k averages successes over the configured k attempts per task. Missing attempts
and execution/scoring failures do not count as successes. These are empirical
run statistics, not a subsampling estimator. Resource means use only measured
attempts; token and timing coverage are reported separately. Missing usage is
not a zero cost. Three-task checks demonstrate functionality, not benchmark rankings.

`EntropyAnalysis` aligns position 1 to the first token of each request explicitly
marked as following tool feedback. Geometric bins use a ratio of 2 by default,
plot their geometric midpoints on a logarithmic x-axis, and require at least five
observations per run/outcome/bin. The y-axis is renormalized observed top-K entropy
in nats, not full-vocabulary entropy. Values are token-weighted; bands show
mean ± descriptive standard error, not confidence intervals (tokens are correlated).
All bins, boundaries, token/call counts and suppressed-bin counts remain available.

The length scatter uses log10 **measured output tokens**, not the number of captured
probability records, against mean entropy over observed probability records.
A two-standard-deviation covariance ellipse is drawn only for groups with at
least ten samples; it is not a confidence region for the mean. Incomplete capture
remains visible in coverage. Direct inference has no post-tool curve. Legacy
sidecars without explicit attribution cannot supply one. The older `RequestEntropy`
plugin remains available with its distinct equal-call, fixed-width-bin statistics.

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
(or `~/.cache/alphadiana/annotations`); override with `cache_dir=` when needed.

Explicit analysis settings override environment defaults and enable annotations:

```python
report = ad.analyzer(saved, model="another-judge", base_url="https://judge.example/v1")
report.export("figures/another-judge")
```

Analysis precedence is explicit `model/base_url/api_key` → corresponding
`ANALYSIS_*` variable → existing judge fallback (`OPENAI_MODEL`, then
`OPENAI_MODEL_NAME`, then `JUDGE_MODEL`; `OPENAI_BASE_URL`, then `JUDGE_API_BASE`;
`OPENAI_API_KEY`). Each field resolves independently. Configure `ANALYSIS_API_KEY`
when the analysis provider uses a different credential. Merely setting environment
variables does not enable annotations: `ad.analyzer(saved)` remains offline.
There is no built-in judge endpoint/model/credential; missing required values fail
at construction. The scoring `llm_judge` remains independent and ignores
`ANALYSIS_*`; use its existing explicit `judge_model/api_base/api_key` settings
for a separate grading provider.

For custom taxonomies, provider options or individual plugins, retain the explicit
plugin interface below. Supply either `plugins=` or Analyzer judge options; mixing
them raises rather than silently overriding plugin configuration. Caller-created
plugins retain their own lifecycle:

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

Action annotation now defaults to **LLM-selected semantic boundaries and labels
over complete saved trajectories** (`llm-trajectory-actions-v1`). Both
`ActionAnnotations(...)` and `ad.analyzer(saved, judge=True)` use this method.
The normal case makes one judge request per trajectory, not one per action.
No `action_targets` artifact or rule-based split is required.

The classifier reuses the definitions and operational rules from the canonical
[human protocol](../../alphadiana/analysis/actions/action_prompt.md), including the priority
Finalization > Tool Use > Verification > Reasoning > Planning > Understanding
between functions actually evidenced by a span. It does not use keyword labels.
The model chooses ranges inside logged text; Python validates ordered, complete,
nonoverlapping Unicode source ranges. Actual logged calls remain indivisible;
user/system messages and tool observations are context, not targets. Reports save
exact selected text, source pointers, offsets, trace hashes, action IDs, request
digests and labels. The raw trace and result index are never rewritten.

Input defaults to a conservative 200,000-token budget, 262,144-token context and
16,384 output tokens. **Set `context_window` and `output_budget` to the judge's
documented capacity** when using a different model. The estimator uses UTF-8
bytes plus framing allowance, an upper bound for byte-based tokenizers rather
than a measured provider token count. Large requests are windowed only between
logged source blocks with context-only overlap. An indivisible source that does
not fit fails explicitly; no text is truncated or divided by character rules.
Malformed/incomplete model output fails the analysis instead of producing a
partial action count or falling back to rules. Retry is explicit; valid cache
entries are reused only for the exact source, prompt, model and settings.

For the original fixed-target human audit only, explicitly select
`ActionAnnotations(protocol="human-protocol-v2", cache_dir="audit-cache")`.
That mode still requires the trace-bound `action_targets` artifact, with
`schema_version: 1`, `trace_sha256`, and `items` containing the original `item_id`,
`full_text`, `context_text`, `following_text`, and optional `sequence_index`.
Do not resegment the original human targets when reproducing that comparison.

Historical character segmentation is retained in
`analysis/actions/llm_annotations.py`; the supported explicit `custom-spans-v1`
option writes `legacy_custom_annotated_actions`. Historical keyword labels remain
available at `analysis/actions/keyword_baseline.py` for old scripts. Neither is called by
the standard Analyzer pipeline. Analyzer report schema v2 removes the old `execution.actions`,
`execution.action_composition` and `execution.action_transitions` tables and figures.
Use `annotated_actions` for the new measurement; keep historical exports unchanged.
Offline analysis without a judge still computes
scores/resources/entropy, but produces no substitute action labels or action plots.

To run the retained character method explicitly, use your historical taxonomy
and an independent output directory:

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

This retains the old rule for choosing boundaries and still uses a model for
labels. For the separate, fully deterministic historical method, explicitly call
`extract_action_event_rows(bundle, harness="directllm")` from
`alphadiana.analysis.actions.keyword_baseline`; `bundle` is a `RunBundle` loaded through
`alphadiana.results.reader.load_run_bundle`. Neither method replaces the
LLM default. Compare their outputs as different measurements.

All new action reports declare `calibration_inherited: false`. Sharing six label
names or classification rules does not transfer agreement measured on different
boundaries, models or data. The LLM segmentation needs its own inspected pilot;
the original fixed-target agreement study does not validate it.

Failure annotations assign overlapping labels to unsuccessful or unscored traces.
The default 17 categories cover task/interface, reasoning, tool interaction,
verification and operational failures; custom taxonomies use `taxonomy={code: definition}`.
Each positive label requires an exact quote from the supplied trace. Percentages
use successfully annotated eligible traces as the denominator and can sum above
100%. Missing traces are excluded and reported, never treated as negative labels.
Oversized traces fail explicitly at `max_trace_chars`; they are not silently truncated.
An exact quote checks evidence presence, not whether the model's interpretation is
correct. Model labels require human sampling before scientific conclusions.

Persistent caches bind the endpoint, model/version, full evidence, prompt,
generation settings and response format. They retain response ID/model and usage,
but not the API key. Keep caches private if task traces contain private material.
Malformed, unsupported or incomplete responses fail explicitly; cached answers
are revalidated. A model ID alone is not an immutable weight revision.

Providers default to JSON-object output. Pass `response_format` for a provider's
supported structured-output schema and `extra_body` for explicit provider options.
Use a single `label` string for action responses; failure responses require a
`labels` array of `{code, quote}` objects. Schema enforcement does not replace
validation or human review. The scoring judge requires an actual boolean
`correct` and a string `rationale`; strings such as `"false"` are rejected.

Rescored artifacts refer to their original sidecars. Keep both directories when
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
artifact objects and one label per run. Run file stems and display labels must be distinct so different runs
cannot be merged visually.

## Measured resource usage

Efficiency analysis prefers persisted output-token usage. If the gateway omits
that summary, it can read the retained selected OpenClaw v3 task session offline.
It verifies that the session contains the task text, requires unique assistant
message IDs and complete native usage on every assistant message, and checks the
native input/output/cache totals before aggregation. It does not sum all sessions
in the runtime directory: startup probes and unrelated sessions are excluded.
Each recovered sample includes the source path/hash, request count and native
totals in `usage_provenance`. Original result records remain unchanged.

OpenCode usage can likewise be read from the retained event stream. The saved
prompt must contain the task, session identities must agree, and native step
starts/finishes must pair completely. Output counts retain the native meaning;
reasoning/cache fields are preserved as provenance, not added again to output.

Missing or unverified session data remains unavailable; partial sums are not
presented as total task cost. Native output counts and captured logprob counts
are separate measurements, and request attribution coverage applies only to
observed probability records. It does not assert complete output-token capture.

Additional usage schemas can be supplied as callable extractors through
`ExecutionMetrics(usage_extractors=[...])` and
`EntropyAnalysis(usage_extractors=[...])`. An extractor receives `(artifacts,
record)` and returns `MeasuredUsage(output_tokens, provenance)`, or `None` when
its schema does not apply. Supply an empty list to use only persisted usage.

Native SWE-Agent and Terminus adapters accept `capture_logprobs: true` and
`top_logprobs` for OpenAI-compatible providers that support probability output.
This observes requests around the upstream subprocess without replacing its tool
loop. Capture defaults to off. Missing provider probabilities remain missing;
observed top-K entropy is not full-distribution entropy. Terminus terminal-feedback
attribution requires exact matches to saved native command observations; unmatched
requests are not inferred from their user role alone.

SWE-Agent's native text-token estimate is retained in metadata. Measured efficiency
uses complete provider response usage collected with capture enabled; tool-call
output is included according to provider counters. Incomplete usage is reported as
missing, including when capture is disabled.
