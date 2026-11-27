# Research workspace operations

Start with the [research workspace guide](../../../docs/workspaces/native-research-workspace.md)
to reach the workspace from Core GUI or Python.

- [`service.py`](service.py) dispatches research workspace operations.
- [`schedulers.py`](schedulers.py) owns opt-in polling and shutdown for alerts,
  exports, evaluations and observations.
- [`export_schedules.py`](export_schedules.py) stores export schedules and
  advances due exports when the scheduler ticks.
- [`governance.py`](governance.py) owns backup and restore.
- [Review storage](../../results/review/README.md) owns shared SQLite persistence.
- [Workspace skills](skills/README.md) provide help for the product assistant.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`skills/`](skills/README.md) | These instructions are loaded by the research workspace's product assistant. |
| [`assets.py`](assets.py) | Versioned native prompt/skill assets and immutable transitive resolutions. |
| [`assistant.py`](assistant.py) | Evidence-bound assistant preparation and explicit owner-routed action previews. |
| [`conversations.py`](conversations.py) | Assistant message projections from the canonical native execution event log. |
| [`delivery.py`](delivery.py) | Durable action receipts around Core's ID-only callout effect. |
| [`discussions.py`](discussions.py) | Source-bound review discussions with Core identity and canonical receipts. |
| [`evaluation_lifecycle.py`](evaluation_lifecycle.py) | Durable live/backfill admission around existing evaluator and execution owners. |
| [`evaluators.py`](evaluators.py) | Versioned ancillary evaluators over Diana's reference-free measurement inputs. |
| [`evidence.py`](evidence.py) | Bound native API reads to immutable snapshots of one workspace run. |
| [`executions.py`](executions.py) | Bounded background native executions with durable admission and event replay. |
| [`experiments.py`](experiments.py) | Freeze Studio inputs, then submit experiments to the canonical JobManager. |
| [`export_schedules.py`](export_schedules.py) | Explicit export schedules, one pending window each, using existing export jobs. |
| [`exports.py`](exports.py) | Resumable public export materialization with fixed source watermarks. |
| [`gates.py`](gates.py) | Versioned offline gate policy and explicitly approved baseline identity. |
| [`governance.py`](governance.py) | Native portable backups, export projections and explicit lifecycle admission. |
| [`inspection.py`](inspection.py) | Bind existing workflow readers to one source row and bounded workspace files. |
| [`investigation.py`](investigation.py) | Bounded investigation tools and drafts delegated to their canonical owners. |
| [`media.py`](media.py) | On-demand, source-bound media; remote references never cause network reads. |
| [`monitoring.py`](monitoring.py) | Canonical workspace populations, portable dashboards and durable alert states. |
| [`monitoring_facts.py`](monitoring_facts.py) | Project canonical evaluator/gate evidence and exact case/experiment links. |
| [`payloads.py`](payloads.py) | Bounded reads and comparisons of the same public inspection projection. |
| [`pricing.py`](pricing.py) | Immutable USD estimates over canonical, deduplicated physical requests. |
| [`publications.py`](publications.py) | Immutable object publication over the canonical public export pages. |
| [`schedulers.py`](schedulers.py) | Background polling for research alerts, exports, evaluations and observations. |
| [`score_analysis.py`](score_analysis.py) | Offline typed score comparison and protected fixed-manifest calibration. |
| [`service.py`](service.py) | One scoped native operation contract for GUI, Python, CLI and MCP clients. |
| [`studio.py`](studio.py) | Native Studio preparation; all labels resolve before an execution is admitted. |

## Scoped workspace operations

- `service.py` routes API/CLI/GUI/MCP operations to their canonical owners. Shared persistence remains in `results/review/`.
- Saved-evidence reads retain source references and pagination. Mutating operations use request identities and expected revisions.
- Native executions, experiments, evaluations, and deliveries use their existing admission, budget, and receipt lifecycles.
- `schedulers.py` provides opt-in polling and shutdown. Importing this package does not start those schedulers.

## Verification

Use [tests for this capability](../../../tests/unit/services/research/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Service implementations](../README.md).
