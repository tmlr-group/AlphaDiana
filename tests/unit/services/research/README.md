# Research workspace tests

Check workspace operations, provenance, reports, experiment and observation
lifecycle, governance and exports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`conftest.py`](conftest.py) | Local provider transport fixtures; no external model service is used. |
| [`test_assets.py`](test_assets.py) | Checks text chat composition and message placeholders; labels and nested edits cannot change prepared bytes. |
| [`test_assistant_exports.py`](test_assistant_exports.py) | Protected inspection and assistant projections, source-bound citations, validated drafts, and digest-preserving export recovery. |
| [`test_campaign_facts.py`](test_campaign_facts.py) | Checks campaign comparison keeps versions populations and known zero; missing or changed binding prevents passing gate. |
| [`test_conversations.py`](test_conversations.py) | Checks tools followup and restart reopen one canonical conversation; unadmitted model write retains reply without an effect. |
| [`test_delivery_http.py`](test_delivery_http.py) | Checks unknown effect reopens and reconciles without resending; non 2xx and preflight failures do not retry. |
| [`test_discussions.py`](test_discussions.py) | Checks thread replies reactions mentions and assignment use one source; masked comment projection and changed source refuse retarget. |
| [`test_evaluators.py`](test_evaluators.py) | Typed saved evaluators, strict model projections, calibration, live rule recovery, durable budgets, cancellation, retention, and failure evidence. |
| [`test_executions_http.py`](test_executions_http.py) | Checks actual sdk stream and no duplicate paid dispatch; cancel during stream does not dispatch second variant. |
| [`test_experiments.py`](test_experiments.py) | Checks actual runner paired experiment and idempotent submission; seeded assignment is frozen and reproducible. |
| [`test_gates.py`](test_gates.py) | Checks recorded gate monitoring preserves incomplete and known zero; changed declared environment cannot reuse an ordinary comparison. |
| [`test_inspection.py`](test_inspection.py) | Checks exact attempt not latest and public projection; workspace qualified source required for authenticated reader. |
| [`test_media_pricing.py`](test_media_pricing.py) | Checks media loads on demand verifies digest and never fetches remote; media upload backup restore and retention preserve source identity. |
| [`test_monitoring_governance.py`](test_monitoring_governance.py) | Saved-run metrics, portable dashboards, alert transitions, paginated exports, coordinated backup/restore, and retention. |
| [`test_object_exports.py`](test_object_exports.py) | Immutable export uploads, partial acknowledgements, cancellation/resume, scheduled windows, restored publications, retention, and polling admission. |
| [`test_scheduler_events.py`](test_scheduler_events.py) | Checks optional monitor reuses query rule and local inbox receipt; default monitor is disabled and expired service authority cannot send. |
| [`test_trial_selection.py`](test_trial_selection.py) | Checks selected trial freezes nested labels and hands off actual runner; saved selection rejects unknown variant and cas conflicts. |
| [`test_workspace_observation_index.py`](test_workspace_observation_index.py) | Checks index replays reads and restores retained rows; schema two upgrades without removing legacy receipts. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/services/research` in the qualified development environment.

Parent guide: [Service behavior tests](../README.md).
