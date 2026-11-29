# Saved-run analysis

Use `ad.analyzer(...)` to compose measurements and export their results.

| Owner | Job |
| --- | --- |
| [`campaigns.py`](campaigns.py) | Resolve public campaign identities and populations from canonical results |
| [`command_api.py`](command_api.py) | Versioned, lazy offline-analysis command boundary |
| [`delivered.py`](delivered.py) | Export delivered-evidence reports from the same inspection projection |
| [`evidence.py`](evidence.py) | Own one evidence snapshot and give plugins disposable projections |
| [`flashinfer.py`](flashinfer.py) | Report offline FlashInfer coverage from persisted results |
| [`workflow.py`](workflow.py) | Measure all saved attempts and report coverage |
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

## Analysis inputs and outputs

- Open existing run artifacts, then compose measurements with `ad.analyzer(...)`. Saved evidence is the input authority.
- Pure offline measurements do not call a model. Judge-backed annotations require explicit provider settings and create cached judgment evidence.
- Keep score validity and latest-attempt selection in `results/`; analysis projects those records into tables, figures, and reports.

## Verification

Use [tests for this capability](../../tests/unit/analysis/README.md) to select affected tests.

Parent guide: [Package ownership](../README.md).
