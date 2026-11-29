# Bio exchange schemas

JSON Schemas describe evaluation manifests, public tasks, candidate scores and
knowledge-graph snapshots, nodes and edges. The sibling schema exporter
produces these files.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio_candidate_scores.json`](bio_candidate_scores.json) | JSON Schema for CandidateScores; describes valid records, not measured outcomes. |
| [`bio_evaluation_manifest.json`](bio_evaluation_manifest.json) | JSON Schema for BioManifest; describes valid records, not measured outcomes. |
| [`bio_kg_edge.json`](bio_kg_edge.json) | JSON Schema for KGEdge; describes valid records, not measured outcomes. |
| [`bio_kg_node.json`](bio_kg_node.json) | JSON Schema for KGNode; describes valid records, not measured outcomes. |
| [`bio_kg_snapshot.json`](bio_kg_snapshot.json) | JSON Schema for KGSnapshotManifest; describes valid records, not measured outcomes. |
| [`bio_public_task.json`](bio_public_task.json) | JSON Schema for BioPublicTask; describes valid records, not measured outcomes. |

## Domain contract and usage

- These files are generated JSON Schemas for task, evaluator, score, and knowledge-graph records.
- Check with `python -m alphadiana.benchmarks.bio.schema_export`; add `--write` only when deliberately regenerating owner-controlled schemas.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Historical Bio imports](../README.md).
