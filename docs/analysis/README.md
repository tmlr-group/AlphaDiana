# Saved-run analysis

Use these guides to reopen evidence and produce analysis tables or figures.
The [analysis package](../../alphadiana/analysis/README.md) owns the report
implementations. The [Python quick start](../getting-started/python-api.md#reopen-and-rescore)
shows how to open and rescore an existing run.

| Task | Guide and output |
| --- | --- |
| Inspect retained Bio provider exchanges | [Saved Bio observations](../../extensions/bio/docs/analysis/native-bio-observations.md) explains how to read linked messages and tool traces. |
| Compare saved BioLLM embeddings | [Batch evaluation](../../extensions/bio/docs/analysis/biollm-batch.md) describes the saved-embedding inputs and score output. |
| Reopen BioLLM clustering outputs | [Clustering report](../../extensions/bio/docs/analysis/biollm-clustering.md) locates the report and UMAP figures. |
| Measure distances and compare expression | [Pertpy energy distance](../../extensions/bio/docs/analysis/pertpy-energy-distance.md) and [statistical tests](../../extensions/bio/docs/analysis/pertpy-statistics.md) describe the resulting measurements and reports. |

[Saved-run analysis](saved-run-analysis.md) owns built-in measurements, optional
model judgments, custom plugins and figure exports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`saved-run-analysis.md`](saved-run-analysis.md) | Compute saved-run measurements, optional model judgments, plugin outputs, tables, and figures. |

## Reading and maintaining this section

- Start from an existing saved run. Distinguish offline measurements from explicitly configured model-judge annotations.
- Keep each report linked to its evidence population, coverage, and source artifacts.

Parent guide: [AlphaDiana documentation](../README.md).
