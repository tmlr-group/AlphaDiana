# Diana namespace additions

This source tree contains workload files installed under their established Diana import names. See [benchmark providers](benchmarks/README.md) and [agent providers](harness/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmarks/`](benchmarks/README.md) | The robotics catalog maps prepared task sources to execution and scoring. |
| [`data_preprocess/`](data_preprocess/README.md) | Robotics preparation owns builders, snapshots and preparation protocols. |
| [`harness/`](harness/README.md) | Start with the Direct VLA agent for the native-policy execution boundary. |
| [`integrations/`](integrations/README.md) | See Apollo modules for the extension's provider and compatibility paths. |
| [`scorer/`](scorer/README.md) | Native episode scorer reads retained execution evidence and determines score validity. |

## Domain contract and usage

- This payload contributes the domain owners listed above through the companion registration entry point.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robotics registration](../README.md).
