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
catalog bytes remain unchanged by the issue-139 ownership consolidation.

Legacy scene snapshots must be regenerated, then their prepared builds rebuilt
with builder version 5. A runtime scene sweep is no longer required.
