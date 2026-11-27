# Dashboard and workspaces

Use the [dashboard guide](dashboard.md) to open the Core GUI, view a result or
manage evaluation jobs. The [research workspace guide](native-research-workspace.md)
explains workspace setup, roles and Python operations.

| Task | Guide |
| --- | --- |
| Review source-linked output and build a regression case | [Native review workspace](native-review-workspace.md) |
| Resume a saved investigation | [Assistant conversations](native-assistant-conversations.md) |
| Inspect and index observations | [Observation lifecycle](native-observation-lifecycle.md), [observation index](native-observation-index.md) |
| Export workspace objects or index observations | [Object exports](native-object-exports.md), [observation lifecycle](native-observation-lifecycle.md) |

Diana owns the [evaluation service](../../alphadiana/services/evaluation/README.md),
[research operations](../../alphadiana/services/research/README.md) and
[review persistence](../../alphadiana/results/review/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`dashboard.md`](dashboard.md) | AlphaCore GUI provides a local React and FastAPI application over Diana dashboard API version 1 for launching and monitoring evaluations without editing YAML by hand. |
| [`native-assistant-conversations.md`](native-assistant-conversations.md) | Prepare an evidence response with checked sources, an exact saved connection and explicit call/output/deadline limits. |
| [`native-object-exports.md`](native-object-exports.md) | The native workspace can publish its public, fixed-source export pages to an explicit server-owned immutable HTTP destination. |
| [`native-observation-index.md`](native-observation-index.md) | The research inspector can index committed result rows without a model or an external engine. |
| [`native-observation-lifecycle.md`](native-observation-lifecycle.md) | The workspace indexes committed run rows and execution events, supports full input/output inspection, and admits versioned pricing and evaluators. |
| [`native-research-workspace.md`](native-research-workspace.md) | Native object exports and schedules reuse the durable public export owner and the server's workspace grants. |
| [`native-review-workspace.md`](native-review-workspace.md) | Diana owns source-linked review evidence and immutable regression cases. |

## Reading and maintaining this section

- Choose dashboard operations for evaluation jobs or research workspace operations for source-linked evidence and scoped actions.
- Use live capability schemas and receipts. Mutating or model-backed operations retain their existing permissions, budgets, and lifecycle rules.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](../development/release-documents.md); navigation alone does not define package contents.

Parent guide: [AlphaDiana documentation](../README.md).
