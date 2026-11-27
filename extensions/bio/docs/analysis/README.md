# Bio analysis guides

[Native observations](native-bio-observations.md) explains saved-run inspection.
[BioLLM batch](biollm-batch.md) and [clustering](biollm-clustering.md) cover exports.
[Energy distance](pertpy-energy-distance.md) and [statistical tests](pertpy-statistics.md)
describe analysis of prepared inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`biollm-batch.md`](biollm-batch.md) | Compute batch and integration metrics from saved embeddings, then reopen CSV reports and comparison figures. |
| [`biollm-clustering.md`](biollm-clustering.md) | Cluster saved cell embeddings, retain labels and UMAP coordinates, and reopen the report. |
| [`native-bio-observations.md`](native-bio-observations.md) | Project saved Bio episodes into provider evidence without rerunning the subject. |
| [`pertpy-energy-distance.md`](pertpy-energy-distance.md) | Measure group energy distances on a supplied cell representation and reopen the saved matrix. |
| [`pertpy-statistics.md`](pertpy-statistics.md) | Analyze supplied single-cell data with statistical tests, reference annotations, and perturbation-analysis APIs. |

## Verification

Use [the affected capability tests](../../../../tests/unit/analysis/README.md).

Parent guide: [Bio extension guides](../README.md).
