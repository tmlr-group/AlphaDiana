# Harness task catalogs

`robocasa365_target50.jsonl` contains the 50 official task identities and
registry horizons. It does not store sampled scenes or instructions.
Its `.meta.json` sidecar binds protocol version 3, pinned revisions and content
digest. See [UPSTREAM.md](../UPSTREAM.md) for source verification and regeneration.

`libero_task_catalog.jsonl` contains the 130 standard LIBERO task identities
and Initial-State counts. `liberopro_task_catalog.jsonl` contains the ordered
task names for all 16 published Pro cells. Their sidecars bind the selected
VLA harness revision, simulator revision, Pro asset revision where applicable,
row count and content digest. Runtime simulator source stays inside the harness
images; these catalogs are the only host-side task registry authority.

The native benchmark readers use these snapshots directly through
`benchmarks/robotics/_catalogs.py`. There is no second set of catalog copies
under the benchmark package. Tests bind the snapshot bytes and public task
projections; sidecars retain the recorded producer, revision, and content identities.

Legacy RoboCasa scene snapshots must be regenerated and their prepared builds
rebuilt with RoboCasa builder version 5. A runtime scene sweep is no longer
required. LIBERO and LIBERO-Pro have separate builder versions and protocols.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`libero_task_catalog.jsonl`](libero_task_catalog.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`libero_task_catalog.meta.json`](libero_task_catalog.meta.json) | Catalog provenance sidecar: producer/source pins, recorded catalog identity, and protocol metadata checked with the adjacent snapshot. |
| [`liberopro_task_catalog.jsonl`](liberopro_task_catalog.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`liberopro_task_catalog.meta.json`](liberopro_task_catalog.meta.json) | Catalog provenance sidecar: producer/source pins, recorded catalog identity, and protocol metadata checked with the adjacent snapshot. |
| [`robocasa365_target50.jsonl`](robocasa365_target50.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`robocasa365_target50.meta.json`](robocasa365_target50.meta.json) | Catalog provenance sidecar: producer/source pins, recorded catalog identity, and protocol metadata checked with the adjacent snapshot. |
| [`robocasa365_target50_issue613.jsonl`](robocasa365_target50_issue613.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`robocasa365_target50_issue613.meta.json`](robocasa365_target50_issue613.meta.json) | Catalog provenance sidecar: producer/source pins, recorded catalog identity, and protocol metadata checked with the adjacent snapshot. |

## Domain contract and usage

- These files are the canonical task catalog authority, with content/revision sidecars and asset bindings.
- Refresh catalogs through the owning preparer, preserving sidecar and runtime revision bindings.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md).

Parent guide: [Robotics data preparation](../README.md).
