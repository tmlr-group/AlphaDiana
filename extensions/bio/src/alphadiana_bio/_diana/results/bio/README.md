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
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio evidence](../README.md).
