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

The LIBERO-Pro and current RoboCasa target50 files also supply the native
benchmark catalog readers. Historical copies under `benchmarks/robotics` are
generated compatibility views and are checked byte-for-byte; benchmark runtime
does not select them as a second authority. See that directory's README for
the explicit refresh/check command. Existing sidecars, producer pins and all
catalog bytes identify the recorded input snapshots.

Legacy scene snapshots must be regenerated, then their prepared builds rebuilt
with builder version 5. A runtime scene sweep is no longer required.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`libero_task_catalog.jsonl`](libero_task_catalog.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`libero_task_catalog.meta.json`](libero_task_catalog.meta.json) | JSON resource with `protocol`, `row_count`, `sha256`, `upstream_pins` fields. |
| [`liberopro_task_catalog.jsonl`](liberopro_task_catalog.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`liberopro_task_catalog.meta.json`](liberopro_task_catalog.meta.json) | JSON resource with `protocol`, `row_count`, `sha256`, `upstream_pins` fields. |
| [`robocasa365_target50.jsonl`](robocasa365_target50.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`robocasa365_target50.meta.json`](robocasa365_target50.meta.json) | JSON resource with `protocol`, `upstream_pins`, `source_registry`, `source_registry_sha256` fields. |
| [`robocasa365_target50_issue613.jsonl`](robocasa365_target50_issue613.jsonl) | Prepared task catalog rows; preserve task identity, order, and the matching metadata digest. |
| [`robocasa365_target50_issue613.meta.json`](robocasa365_target50_issue613.meta.json) | JSON resource with `protocol`, `upstream_pins`, `source_registry`, `source_registry_sha256` fields. |

## Domain contract and usage

- These files are the canonical task catalog authority, with content/revision sidecars and asset bindings.
- Refresh catalogs through the owning preparer. Compatibility copies under benchmarks are not an independent authority.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robotics data preparation](../README.md).
