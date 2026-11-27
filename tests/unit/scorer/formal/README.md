# Formal scorer tests

Check declared protocols, extraction, equivalence and answer scoring against
concrete expected outcomes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_declared.py`](test_declared.py) | Declared-answer regions, thinking and answer tags, branch vote keys, and agreement between voting and scoring. |
| [`test_environment.py`](test_environment.py) | Environment-grader lookup, unscoreable results, and early refusal by the offline grading gate. |
| [`test_equivalence.py`](test_equivalence.py) | Presentation normalization, idempotence, exact rational equality, and rejection of unequal or missing answers. |
| [`test_extract.py`](test_extract.py) | Boxed, tagged, stated, trailing-integer, and JSON answers, including precedence, malformed blocks, and thinking regions. |
| [`test_integer_answers.py`](test_integer_answers.py) | Integer-answer normalization and accepted presentation forms, with rejection of prose and unsupported values. |
| [`test_math_parity.py`](test_math_parity.py) | Legacy mathematical answer forms, symbolic equality, scoring tolerance, grouped values, wrong answers, and partial LaTeX markup. |
| [`test_protocol_boundaries.py`](test_protocol_boundaries.py) | Versioned formal policies and the distinction between tolerant scoring and exact consensus grouping. |
| [`test_registry.py`](test_registry.py) | Grader dispatch, cached instances, protocol conformance, duplicate-registration refusal, unknown IDs, and unscoreable outcomes. |
| [`test_symbolic.py`](test_symbolic.py) | Numeric and symbolic equivalence, bounded worker execution, malformed syntax, failure isolation, and rejection of executable Python syntax. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/scorer/formal` in the qualified development environment.

Parent guide: [Scorer tests](../README.md).
