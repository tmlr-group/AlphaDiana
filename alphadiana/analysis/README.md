# Saved-run analysis

Use `ad.analyzer(...)` to compose measurements and export their results.

| Owner | Job |
| --- | --- |
| `pipeline.py` | Compose Analyzer plugins, validate their output and manage judge lifetimes |
| `measurements.py` | Define measurement/figure contracts; compute execution resources and token/request entropy |
| `export.py` | Project canonical sample statistics into run reports; export declared tables and figures |
| `judge_client.py` | Resolve model settings, call the judge and cache validated responses |
| `failure_annotations.py` | Annotate failure evidence with the failure taxonomy |
| `actions/llm_annotations.py` | Segment and label full saved trajectories with an LLM |
| `actions/protocol.py`, `actions/action_prompt.md` | Share action labels and the explicit fixed-target audit contract |
| `actions/keyword_baseline.py` | Run the historical keyword classification method explicitly |
| `actions/features.py` | Extract record features and cluster their views |
| `actions/trajectories.py` | Compute action-sequence motifs/outcomes and select representative cases |
| `actions/action_space_report.py` | Export action-space views with their explicit data-view labels |
| `actions/trajectory_report.py` | Export trajectory discussion and LaTeX |
| `insights/` | Assemble comparison corpora, claims, case anchors and insight reports |
| [`commands/`](commands/README.md) | Implement the versioned offline analysis operations exposed by [`command_api.py`](command_api.py) |

Persisted records, traces, score status and latest-sample statistics live in `alphadiana/results/`. Raw/Int16 logprob conversion remains in `alphadiana/results/logprobs.py`, shared by execution and measurement.

Default action annotations use LLM segmentation of the full trajectory. Fixed-target audit and historical custom spans require explicit protocols. Keyword classification never substitutes for an unsuccessful LLM annotation.

## Report language

Offline report writers generate English reports. Behavior insight exports contain one Markdown report, `behavior_insights.md`. Trajectory exports contain `gpqa_trajectory_appendix.tex` and `gpqa_trajectory_discussion.md`; the latter uses the `discussion` output key and `render_trajectory_discussion` public renderer.

Report and corpus helpers include `write_behavior_insight_outputs`, `write_trajectory_outputs`, and `load_insight_corpus_specs`. The output filename map is `BEHAVIOR_INSIGHT_OUTPUT_FILENAMES`.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`actions/`](actions/README.md) | Parse saved trajectories, label actions under a shared protocol and produce action-space or trajectory reports. |
| [`commands/`](commands/README.md) | These entry functions expose action-space, behavior-insight and GPQA trajectory analyses. |
| [`insights/`](insights/README.md) | Build evidence corpora and source-linked cases, evaluate claims and turn the results into behavior reports. |
| [`campaigns.py`](campaigns.py) | Public campaign identities and populations from existing result authorities. |
| [`command_api.py`](command_api.py) | Versioned, lazy offline analysis command operations. |
| [`delivered.py`](delivered.py) | Export the same deterministic delivered-evidence report used by inspection. |
| [`evidence.py`](evidence.py) | Own one evidence snapshot and give each plugin a disposable projection. |
| [`export.py`](export.py) | Run report projections and declarative table/figure exports. |
| [`failure_annotations.py`](failure_annotations.py) | Evidence-backed, overlapping failure labels over unsuccessful trajectories. |
| [`flashinfer.py`](flashinfer.py) | Offline FlashInfer coverage report from canonical persisted Diana results. |
| [`judge_client.py`](judge_client.py) | Cached, strict JSON judgments with explicit provider provenance. |
| [`measurements.py`](measurements.py) | Batch measurements over saved runs: reliability, usage, and token/request entropy. |
| [`pipeline.py`](pipeline.py) | Compose measurement plugins over saved evidence and manage judge lifetimes. |
| [`workflow.py`](workflow.py) | Whole-workflow measurements over all saved attempts, with explicit coverage. |

## Analysis inputs and outputs

- Open existing run artifacts, then compose measurements with `ad.analyzer(...)`. Saved evidence is the input authority.
- Pure offline measurements do not call a model. Judge-backed annotations require explicit provider settings and create cached judgment evidence.
- Keep score validity and latest-attempt selection in `results/`; analysis projects those records into tables, figures, and reports.

## Verification

Use [tests for this capability](../../tests/unit/analysis/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
