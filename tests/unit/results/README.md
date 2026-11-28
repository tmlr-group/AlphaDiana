# Saved result tests

Check persistence, reconstruction, score status and provenance for saved runs.
Review state and case operations have their own child tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`review/`](review/README.md) | Check source origins, persisted rubrics, review decisions and case regression operations. |
| [`test_apollo_score_import.py`](test_apollo_score_import.py) | Checks import keeps full population and upstream method identity; changed captured bytes are rejected. |
| [`test_continuous_scores.py`](test_continuous_scores.py) | Checks declared finite continuous scores are valid without a boolean; missing or invalid numeric measurements stay unscored. |
| [`test_rescore_evaluator_error.py`](test_rescore_evaluator_error.py) | Checks successful rescore supersedes ale evaluator failure; rescore keeps unrelated solver failure. |
| [`test_saved_provider_inspection.py`](test_saved_provider_inspection.py) | Checks preserves repeated calls and supplied projection; wrong identity fails without bio summary. |
| [`test_timeout_status.py`](test_timeout_status.py) | Checks current runtime failure ignores timeout in retry log; reopening native protocol error does not invent a timeout score. |
| [`test_trace_multiplicity.py`](test_trace_multiplicity.py) | Checks result store preserves calls errors and repeated messages; reasoning projection preserves repeated entries. |
| [`test_direct_request_graph.py`](test_direct_request_graph.py) | Checks captured single request context and reasoning are linked; repeated response content does not guess attribution. |
| [`test_gantt_timing.py`](test_gantt_timing.py) | Checks nested parent span is displayed but not parallel work; real parallel windows and boundary touching are distinct. |
| [`test_provider_capture.py`](test_provider_capture.py) | Checks captured usage joins by identity not line order; duplicate provider identity is rejected. |
| [`test_terminal_flow.py`](test_terminal_flow.py) | Checks real native verifier feedback and output binding; captured terminal context has ten requests not eleven. |

| [test_robotics_inspection.py](test_robotics_inspection.py) | Summarize retained robotics outcomes without loading runtime or scoring modules. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/results` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
