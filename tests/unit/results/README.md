# Saved result tests

Check persistence, reconstruction, score status and provenance for saved runs.
Review state and case operations have their own child tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`review/`](review/README.md) | Check source origins, persisted rubrics, review decisions and case regression operations. |
| [`test_apollo_score_import.py`](test_apollo_score_import.py) | Checks import keeps full population and upstream method identity; changed captured bytes are rejected. |
| [`test_bio_protected_scoring.py`](test_bio_protected_scoring.py) | Checks formal comparison uses one existing claim and never reopens test; saved state cannot bypass the upstream decision contract. |
| [`test_celloracle_baseline.py`](test_celloracle_baseline.py) | Checks grn ridge and multistep propagation match closed form; self edges and inactive grn are rejected. |
| [`test_continuous_scores.py`](test_continuous_scores.py) | Checks declared finite continuous scores are valid without a boolean; missing or invalid numeric measurements stay unscored. |
| [`test_rescore_evaluator_error.py`](test_rescore_evaluator_error.py) | Checks successful rescore supersedes ale evaluator failure; rescore keeps unrelated solver failure. |
| [`test_saved_provider_inspection.py`](test_saved_provider_inspection.py) | Checks preserves repeated calls and supplied projection; wrong identity fails without bio summary. |
| [`test_timeout_status.py`](test_timeout_status.py) | Checks current runtime failure ignores timeout in retry log; reopening native protocol error does not invent a timeout score. |
| [`test_trace_multiplicity.py`](test_trace_multiplicity.py) | Checks result store preserves calls errors and repeated messages; reasoning projection preserves repeated entries. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/results` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
