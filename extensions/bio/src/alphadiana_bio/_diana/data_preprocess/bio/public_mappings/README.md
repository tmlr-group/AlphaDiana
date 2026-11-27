# Public Bio mapping snapshots

Versioned mapping records carry the public identifiers used by the preparation
code. The parent package owns the mapping format.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`sha256-5c5d8c5579288447d9d5b86dec35ab6afa0b9edd0f35ccb959d599ad98ada61e.json`](sha256-5c5d8c5579288447d9d5b86dec35ab6afa0b9edd0f35ccb959d599ad98ada61e.json) | Public source, axes, and split membership for STATE fewshot RPE1 (`state-fewshot-rpe1`). |
| [`sha256-67c30bbfcfbacd36dfefee8d0f605112031c50fcd895f64c58be5f26b5b34960.json`](sha256-67c30bbfcfbacd36dfefee8d0f605112031c50fcd895f64c58be5f26b5b34960.json) | Public source, axes, and split membership for STATE fewshot K562 (`state-fewshot-k562`). |
| [`sha256-6b59e40ac6fcdde0289d3cfaee8ef23533a859b8975acfe8468473a37558606d.json`](sha256-6b59e40ac6fcdde0289d3cfaee8ef23533a859b8975acfe8468473a37558606d.json) | Public source, axes, and split membership for STATE zeroshot RPE1 (`state-zeroshot-rpe1`). |
| [`sha256-87ceb38be4341ad5edac6ea8b56ded3a73130f1f86dc15b839dd4bf6246064b1.json`](sha256-87ceb38be4341ad5edac6ea8b56ded3a73130f1f86dc15b839dd4bf6246064b1.json) | Public source, axes, and split membership for STATE fewshot Jurkat (`state-fewshot-jurkat`). |
| [`sha256-96c3558fe0ecb7b90a34304ba94ec930eab747689a1c90cb0013632c9a74f519.json`](sha256-96c3558fe0ecb7b90a34304ba94ec930eab747689a1c90cb0013632c9a74f519.json) | Public source, axes, and split membership for STATE zeroshot HepG2 (`state-zeroshot-hepg2`). |
| [`sha256-b0dfe4301ac557a29d1c029c7eb1291ed1f9b569235dc22c7ae08c24d65682db.json`](sha256-b0dfe4301ac557a29d1c029c7eb1291ed1f9b569235dc22c7ae08c24d65682db.json) | Public source, axes, and split membership for STATE fewshot HepG2 (`state-fewshot-hepg2`). |
| [`sha256-e6573937495f66aaf442fc056560bc7635eaa41799cfd57cfa7ee8d70c0761ec.json`](sha256-e6573937495f66aaf442fc056560bc7635eaa41799cfd57cfa7ee8d70c0761ec.json) | Public source, axes, and split membership for STATE zeroshot K562 (`state-zeroshot-k562`). |
| [`sha256-f8817032d32882852098003c5092acde405d29b85975fd388b4050994923b572.json`](sha256-f8817032d32882852098003c5092acde405d29b85975fd388b4050994923b572.json) | Public source, axes, and split membership for STATE zeroshot Jurkat (`state-zeroshot-jurkat`). |

## Domain contract and usage

- These immutable source, axis, and split-membership mappings are resolved by `state_mapping.py`.
- Their digests bind STATE runtime specifications. Change mappings through the owning preparation workflow.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Bio data preparation](../README.md).
