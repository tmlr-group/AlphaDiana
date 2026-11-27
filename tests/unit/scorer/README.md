# Scorer tests

Test Bio scoring and formal or mathematical answer checking through the
corresponding scorer modules.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Check scoring configuration, bundle and image boundaries, candidate model validation and metric calculation. |
| [`formal/`](formal/README.md) | Check declared protocols, extraction, equivalence and answer scoring against concrete expected outcomes. |
| [`test_answer_candidates.py`](test_answer_candidates.py) | 1 test functions covering published answer candidates import resolves to owner. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/scorer` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
