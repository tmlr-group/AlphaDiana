# Evaluation scorers

Scorers convert candidate output to scores and reasons under a declared
contract. The registry selects implementations by the scorer key declared in a run.

- [Bio scoring contracts](../../extensions/bio/src/alphadiana_bio/_diana/scorer/bio/README.md)
- [Robotics episode scorer](../../extensions/robotics/src/alphadiana_robotics/_diana/scorer/README.md)
- [`answer_candidates.py`](answer_candidates.py) extracts candidates from free-form
  responses and normalizes values for the runner and its scorers. The published
  import `alphadiana.scorer.answers` points to this module.
- [`exact_match.py`](exact_match.py) scores runner answers using math and choice
  normalization. The formal registry's [`exact_match`](formal/exact.py) checks
  prepared text answers after stripping presentation wrappers.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`formal/`](formal/README.md) | The formal registry, environment and declared protocols select rule-based checking for supported answer formats and produce structured score outcomes. |
| [`math/`](math/README.md) | Final-answer extraction reads the visible region of a mathematical response and honors an explicit answer block. |
| [`answer_candidates.py`](answer_candidates.py) | Extract and normalize answer candidates for the runner and its scorers. |
| [`answers.py`](answers.py) | Published import path for answer candidate extraction. |
| [`base.py`](base.py) | Base classes for scoring agent responses. |
| [`exact_match.py`](exact_match.py) | Exact-match scorer with math-aware normalization. |
| [`integer.py`](integer.py) | Integer-answer grading, as used by AIME-style benchmarks. |
| [`judge_config.py`](judge_config.py) | Explicit provider configuration shared by scoring and trace annotation. |
| [`llm_judge.py`](llm_judge.py) | LLM-as-a-judge scorer that uses an OpenAI-compatible API. |
| [`math_verify_scorer.py`](math_verify_scorer.py) | Math-verify scorer using symbolic equivalence checking via SymPy. |
| [`numeric.py`](numeric.py) | Numeric scorer with configurable tolerance. |
| [`prepared.py`](prepared.py) | Adapt versioned prepared-data answer policies to Diana scoring and replay. |
| [`registry.py`](registry.py) | Scorer registrations owned by this capability; no workflow imports. |

## Score contract

- The selected scorer converts a completed candidate response into a structured outcome under the benchmark protocol.
- Keep public task data separate from private references, and preserve invalid/missing/error states independently of numeric score values.
- Register implementations here; do not move score semantics into report rendering or agent adapters.

## Verification

Use [tests for this capability](../../tests/unit/scorer/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
