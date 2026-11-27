# Formal answer scoring

The formal registry, environment and declared protocols select rule-based
checking for supported answer formats and produce structured score outcomes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`base.py`](base.py) | The grading contract: one verdict type and the shape every grader implements. |
| [`declared.py`](declared.py) | Historical declared-answer extraction for the exact-match scoring protocol. |
| [`environment.py`](environment.py) | The environment-graded grader id. |
| [`exact.py`](exact.py) | Exact text grading for generic prepared datasets. |
| [`registry.py`](registry.py) | Resolve a ``grader_id`` to its implementation. |

## Prepared answer policies

- The prepared task carries its `grader_id`; `registry.py` resolves that declared policy before grading.
- Keep declared-answer extraction distinct from mathematical final-answer parsing. Their supported fallback regions differ.
- Environment-backed tasks use native success semantics rather than string comparison.

## Verification

Use [tests for this capability](../../../tests/unit/scorer/formal/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Evaluation scorers](../README.md).
