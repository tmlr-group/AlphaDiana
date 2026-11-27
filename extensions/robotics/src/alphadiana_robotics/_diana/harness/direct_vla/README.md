# Direct VLA adapter

Coordinate vision-language-action inference through the native worker and
attach runtime provenance to the returned robotics evidence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Run planner-free robotics episodes through Diana's existing Agent contract. |
| [`native.py`](native.py) | Simulator and OpenPI adapters for one Direct VLA task stream. |
| [`provenance.py`](provenance.py) | Measure a stream's simulator runtime and compare it with the supported one. |
| [`runtime_reference.json`](runtime_reference.json) | JSON resource with `liberopro`, `robocasa`, `robocasa_issue613` fields. |
| [`worker.py`](worker.py) | Run one native robotics task stream in its isolated simulator Python runtime. |

## Domain contract and usage

- The adapter validates inputs, starts the isolated simulator interpreter, and streams native episode evidence.
- Runtime provenance is checked against `runtime_reference.json`; preserve policy inputs, cleanup, and episode identities.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robotics environment and policy harnesses](../README.md).
