# Direct Bio baseline adapters

The direct agent and baseline readers convert prepared CellOracle, GEARS and
prior outputs into candidate artifacts for scoring.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Direct methods over the same public task and candidate-score contract. |
| [`celloracle_artifact.py`](celloracle_artifact.py) | A constructed fixture for ridge GRN fitting and mean knockout propagation. |
| [`gears_artifact.py`](gears_artifact.py) | Load or project GEARS candidate scores for Direct Bio / PerturbHD evaluation. |
| [`gwas_prior.py`](gwas_prior.py) | Project synthetic trait-level L2G evidence onto a public PerturbHD task. |

## Domain contract and usage

- Adapters read public tasks and candidate-score artifacts under the shared Bio contract.
- `celloracle_artifact.py` is a constructed ridge/knockout fixture; `gwas_prior.py` uses synthetic evidence. Their fixture status must remain explicit.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio agent providers](../README.md).
