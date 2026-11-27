# Mathematical answer parsing and equivalence

Final-answer extraction reads the visible region of a mathematical response
and honors an explicit answer block. It supplies the integer and symbolic
graders. The symbolic worker runs the bounded evaluation step.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_symbolic_worker.py`](_symbolic_worker.py) | Evaluate mathematical syntax without evaluating Python source. |
| [`equivalence.py`](equivalence.py) | Decide whether two mathematical answers are the same value. |
| [`final_answer.py`](final_answer.py) | Find the answer a mathematical solution puts forward. |
| [`latex.py`](latex.py) | Normalize the LaTeX a model writes into something comparable. |
| [`symbolic.py`](symbolic.py) | Symbolic grading for answers that are expressions rather than plain numbers. |

## Extraction and equivalence

- Resolve the declared final-answer region before interpreting its mathematical value. Keep extraction and equivalence as separate decisions.
- Use cheap normalized/numeric comparisons before the bounded symbolic worker. The worker evaluates supported syntax, not Python source.
- Preserve timeout and unsupported-expression outcomes; a parsing failure must not become a measured match.

## Verification

Use [tests for this capability](../../../tests/unit/scorer/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Evaluation scorers](../README.md).
