# Saved result tests

Check persistence, reconstruction, score status and provenance for saved runs.
Review state and case operations have their own child tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`review/`](review/README.md) | Check source origins, persisted rubrics, review decisions and case regression operations. |
| [`test_apollo_score_import.py`](test_apollo_score_import.py) | 3 test functions covering import keeps full population and upstream method identity; changed captured bytes are rejected. |
| [`test_bio_protected_scoring.py`](test_bio_protected_scoring.py) | 7 test functions covering formal comparison uses one existing claim and never reopens test; saved state cannot bypass the upstream decision contract. |
| [`test_celloracle_baseline.py`](test_celloracle_baseline.py) | 11 test functions covering grn ridge and multistep propagation match closed form; self edges and inactive grn are rejected. |
| [`test_continuous_scores.py`](test_continuous_scores.py) | 9 test functions covering declared finite continuous scores are valid without a boolean; missing or invalid numeric measurements stay unscored. |
| [`test_rescore_evaluator_error.py`](test_rescore_evaluator_error.py) | 2 test functions covering successful rescore supersedes ale evaluator failure; rescore keeps unrelated solver failure. |
| [`test_saved_provider_inspection.py`](test_saved_provider_inspection.py) | 5 test functions covering preserves repeated calls and supplied projection; wrong identity fails without bio summary. |
| [`test_timeout_status.py`](test_timeout_status.py) | 4 test functions covering current runtime failure ignores timeout in retry log; reopening native protocol error does not invent a timeout score. |
| [`test_trace_multiplicity.py`](test_trace_multiplicity.py) | 2 test functions covering result store preserves calls errors and repeated messages; reasoning projection preserves repeated entries. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/results` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
