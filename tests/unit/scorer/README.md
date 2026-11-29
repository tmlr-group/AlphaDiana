# Scorer tests

Test Bio scoring and formal or mathematical answer checking through the
corresponding scorer modules.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Check scoring configuration, bundle and image boundaries, candidate model validation and metric calculation. |
| [`formal/`](formal/README.md) | Check declared protocols, extraction, equivalence and answer scoring against concrete expected outcomes. |
| [`test_answer_candidates.py`](test_answer_candidates.py) | Checks published answer candidates import resolves to owner. |

| [test_robotics_registration.py](test_robotics_registration.py) | Discover robotics scorers without loading subject agents or Apollo. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/scorer` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
