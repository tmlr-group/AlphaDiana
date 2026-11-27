# Research workspace tests

Check workspace operations, provenance, reports, experiment and observation
lifecycle, governance and exports.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`conftest.py`](conftest.py) | Local provider transport fixtures; no external model service is used. |
| [`test_assets.py`](test_assets.py) | 7 test functions covering text chat composition and message placeholders; labels and nested edits cannot change prepared bytes. |
| [`test_assistant_exports.py`](test_assistant_exports.py) | 6 test functions covering search inspect assistant and exports share protected projection; investigation citations and owner validated drafts. |
| [`test_campaign_facts.py`](test_campaign_facts.py) | 6 test functions covering campaign comparison keeps versions populations and known zero; missing or changed binding prevents passing gate. |
| [`test_conversations.py`](test_conversations.py) | 7 test functions covering tools followup and restart reopen one canonical conversation; unadmitted model write retains reply without an effect. |
| [`test_delivery_http.py`](test_delivery_http.py) | 3 test functions covering unknown effect reopens and reconciles without resending; non 2xx and preflight failures do not retry. |
| [`test_discussions.py`](test_discussions.py) | 2 test functions covering thread replies reactions mentions and assignment use one source; masked comment projection and changed source refuse retarget. |
| [`test_evaluators.py`](test_evaluators.py) | 17 test functions covering builtin scores are typed source bound and reused; saved evaluator scores feed monitoring without new calls. |
| [`test_executions_http.py`](test_executions_http.py) | 9 test functions covering actual sdk stream and no duplicate paid dispatch; cancel during stream does not dispatch second variant. |
| [`test_experiments.py`](test_experiments.py) | 3 test functions covering actual runner paired experiment and idempotent submission; seeded assignment is frozen and reproducible. |
| [`test_gates.py`](test_gates.py) | 7 test functions covering recorded gate monitoring preserves incomplete and known zero; changed declared environment cannot reuse an ordinary comparison. |
| [`test_inspection.py`](test_inspection.py) | 7 test functions covering exact attempt not latest and public projection; workspace qualified source required for authenticated reader. |
| [`test_media_pricing.py`](test_media_pricing.py) | 7 test functions covering media loads on demand verifies digest and never fetches remote; media upload backup restore and retention preserve source identity. |
| [`test_monitoring_governance.py`](test_monitoring_governance.py) | 10 test functions covering canonical metrics and zero missing semantics; recorded time is never invented execution time. |
| [`test_object_exports.py`](test_object_exports.py) | 8 test functions covering partial upload restart cancel resume and manifest; schedules fixed window fairness cancel and new window. |
| [`test_scheduler_events.py`](test_scheduler_events.py) | 3 test functions covering optional monitor reuses query rule and local inbox receipt; default monitor is disabled and expired service authority cannot send. |
| [`test_trial_selection.py`](test_trial_selection.py) | 2 test functions covering selected trial freezes nested labels and hands off actual runner; saved selection rejects unknown variant and cas conflicts. |
| [`test_workspace_observation_index.py`](test_workspace_observation_index.py) | 3 test functions covering index replays reads and restores retained rows; schema two upgrades without removing legacy receipts. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/services/research` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Service behavior tests](../README.md).
