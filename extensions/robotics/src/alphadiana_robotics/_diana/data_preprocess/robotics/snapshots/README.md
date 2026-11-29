# Harness task catalogs

These packaged snapshots are the only host-side task registry authority for the
robotics benchmarks; runtime simulator source stays inside the harness images.
The native benchmark readers use them directly through
`benchmarks/robotics/_catalogs.py`; there is no second copy under the benchmark
package. See [UPSTREAM.md](../UPSTREAM.md) for source verification and
regeneration.

| Catalog | Contents |
| --- | --- |
| [`libero_task_catalog.jsonl`](libero_task_catalog.jsonl) | The 130 standard LIBERO task identities and Initial-State counts |
| [`liberopro_task_catalog.jsonl`](liberopro_task_catalog.jsonl) | The ordered task names for all 16 published LIBERO-Pro cells |
| [`robocasa365_target50.jsonl`](robocasa365_target50.jsonl) | The 50 official RoboCasa task identities and registry horizons; no sampled scenes or instructions |
| [`robocasa365_target50_issue613.jsonl`](robocasa365_target50_issue613.jsonl) | Legacy RoboCasa snapshot: the same task rows, bound to the older RoboCasa revision |

Each catalog has a `.meta.json` provenance sidecar
([LIBERO](libero_task_catalog.meta.json),
[LIBERO-Pro](liberopro_task_catalog.meta.json),
[RoboCasa](robocasa365_target50.meta.json),
[legacy RoboCasa](robocasa365_target50_issue613.meta.json)) that binds:

- the recorded producer and protocol metadata (RoboCasa: protocol version 3);
- the pinned VLA harness revision, simulator revision, and LIBERO-Pro asset
  revision where applicable;
- the row count and content digest of the adjacent snapshot.

## Rules

- Preserve task identity, order and the matching sidecar digest. Tests bind
  the snapshot bytes and public task projections.
- Refresh catalogs only through the owning preparer, preserving sidecar and
  runtime revision bindings.
- Older fixed-scene RoboCasa snapshots are incompatible: regenerate them and
  rebuild their prepared datasets with RoboCasa builder version 5. LIBERO and
  LIBERO-Pro have separate builder versions and protocols.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md).

Parent guide: [Robotics data preparation](../README.md).
