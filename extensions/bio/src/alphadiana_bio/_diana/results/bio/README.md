# Saved Bio evidence

Read saved episodes and observations and materialize score evidence for
downstream use.

- [`locked_run.py`](locked_run.py) reads scores from locked Apollo run artifacts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`locked_run.py`](locked_run.py) | Import a locked Apollo paired run without importing or rerunning Apollo. |
| [`materialization.py`](materialization.py) | Resolve a declared Bio controller rule without inferring it from agreement. |
| [`observations.py`](observations.py) | Deterministic Bio inspection, distinct from scientific scoring or model use. |
| [`saved_episode.py`](saved_episode.py) | Read a retained Bio episode into the existing saved-provider evidence contract. |

## Domain contract and usage

- Read saved episodes/observations, import locked Apollo runs without rerunning them, and materialize explicit controller rules.
- Inspection and imported evidence remain distinguishable from independent scientific scoring.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/results/README.md).

Parent guide: [Bio evidence](../README.md).
