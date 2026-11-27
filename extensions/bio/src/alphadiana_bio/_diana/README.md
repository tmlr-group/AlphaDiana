# Diana namespace additions

This source tree contains workload files installed under their established Diana import names. See [benchmark providers](benchmarks/README.md) and [agent providers](harness/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`analysis/`](analysis/README.md) | Choose a saved-evidence or dataset analysis from the Bio analysis guides. |
| [`benchmarks/`](benchmarks/README.md) | Start with PerturbHD and GEARS. |
| [`bio/`](bio/README.md) | The historical `alphadiana.bio` namespace resolves here. |
| [`data_preprocess/`](data_preprocess/README.md) | The Bio preparation package owns the builders and their artifact contracts. |
| [`harness/`](harness/README.md) | See direct baselines, GEARS and the Pi extension. |
| [`results/`](results/README.md) | Start with the Bio evidence readers for saved material and task observations. |
| [`scorer/`](scorer/README.md) | See Bio scoring for protocol and score result ownership. |
| [`testing/`](testing/README.md) | The Bio Pi fixture supplies constructed local responses to the integration tests. |
| [`workflows/`](workflows/README.md) | Bio example composes the scoring example. |

## Domain contract and usage

- This payload contributes the domain owners listed above through the companion registration entry point.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio registration](../README.md).
