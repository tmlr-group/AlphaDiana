# Bio benchmark providers

Start with [PerturbHD](perturbhd/README.md) and [GEARS](gears_perturb/README.md). [Shared contracts](bio/README.md) describe task and score artifacts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | The benchmark layer owns manifest validation, public task content, knowledge- graph records and candidate score artifacts. |
| [`gears_perturb/`](gears_perturb/README.md) | The benchmark adapter builds evaluation tasks from the configured data. |
| [`perturbhd/`](perturbhd/README.md) | The adapter exposes prepared PerturbHD tasks and connects candidate output to the benchmark scorer. |

## Domain contract and usage

- Adapters register GEARS and PerturbHD alongside the shared Bio task/artifact contracts.
- Keep public task construction separate from protected evaluator loading.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
