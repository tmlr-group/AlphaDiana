# Public Bio mapping snapshots

Versioned mapping records carry the public identifiers used by the preparation
code. The parent package owns the mapping format.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`sha256-5c5d8c5579288447d9d5b86dec35ab6afa0b9edd0f35ccb959d599ad98ada61e.json`](sha256-5c5d8c5579288447d9d5b86dec35ab6afa0b9edd0f35ccb959d599ad98ada61e.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-67c30bbfcfbacd36dfefee8d0f605112031c50fcd895f64c58be5f26b5b34960.json`](sha256-67c30bbfcfbacd36dfefee8d0f605112031c50fcd895f64c58be5f26b5b34960.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-6b59e40ac6fcdde0289d3cfaee8ef23533a859b8975acfe8468473a37558606d.json`](sha256-6b59e40ac6fcdde0289d3cfaee8ef23533a859b8975acfe8468473a37558606d.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-87ceb38be4341ad5edac6ea8b56ded3a73130f1f86dc15b839dd4bf6246064b1.json`](sha256-87ceb38be4341ad5edac6ea8b56ded3a73130f1f86dc15b839dd4bf6246064b1.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-96c3558fe0ecb7b90a34304ba94ec930eab747689a1c90cb0013632c9a74f519.json`](sha256-96c3558fe0ecb7b90a34304ba94ec930eab747689a1c90cb0013632c9a74f519.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-b0dfe4301ac557a29d1c029c7eb1291ed1f9b569235dc22c7ae08c24d65682db.json`](sha256-b0dfe4301ac557a29d1c029c7eb1291ed1f9b569235dc22c7ae08c24d65682db.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-e6573937495f66aaf442fc056560bc7635eaa41799cfd57cfa7ee8d70c0761ec.json`](sha256-e6573937495f66aaf442fc056560bc7635eaa41799cfd57cfa7ee8d70c0761ec.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |
| [`sha256-f8817032d32882852098003c5092acde405d29b85975fd388b4050994923b572.json`](sha256-f8817032d32882852098003c5092acde405d29b85975fd388b4050994923b572.json) | JSON resource with `cell_context`, `gene_axis`, `input_type`, `mode` fields. |

## Domain contract and usage

- These immutable source, axis, and split-membership mappings are resolved by `state_mapping.py`.
- Their digests bind STATE runtime specifications. Change mappings through the owning preparation workflow.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio data preparation](../README.md).
