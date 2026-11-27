# Formal scorer tests

Check declared protocols, extraction, equivalence and answer scoring against
concrete expected outcomes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_declared.py`](test_declared.py) | 10 test functions covering a box only inside thinking loses to the answer that follows; the answer block wins over a distractor outside it. |
| [`test_environment.py`](test_environment.py) | 5 test functions covering the id resolves like any other grader; grading is unscoreable and never collapses into a verdict. |
| [`test_equivalence.py`](test_equivalence.py) | 20 test functions covering normalize strips markdown bold; normalize strips backticks. |
| [`test_extract.py`](test_extract.py) | 25 test functions covering extracts simple boxed value; last box wins when multiple. |
| [`test_integer_answers.py`](test_integer_answers.py) | 3 test functions covering checker is integer normalized; checker rejects disclaimers and prose. |
| [`test_math_parity.py`](test_math_parity.py) | 6 test functions covering v2 normalization forms still compare equal; symbolic equality survives latex. |
| [`test_protocol_boundaries.py`](test_protocol_boundaries.py) | 3 test functions covering formal protocol identity is explicit; formal math preserves percent unit fraction and multianswer rules. |
| [`test_registry.py`](test_registry.py) | 9 test functions covering registry dispatches the declared grader; exact match supports custom data default. |
| [`test_symbolic.py`](test_symbolic.py) | 11 test functions covering numerically equal forms agree without sympy; symbolic equality is recognized. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/scorer/formal` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Scorer tests](../README.md).
