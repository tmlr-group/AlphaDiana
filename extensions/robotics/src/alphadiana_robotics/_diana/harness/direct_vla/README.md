# Direct VLA adapter

Coordinate vision-language-action inference through the native worker and
attach runtime provenance to the returned robotics evidence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Run planner-free robotics episodes through Diana's existing Agent contract. |
| [`native.py`](native.py) | Simulator and OpenPI adapters for one Direct VLA task stream. |
| [`provenance.py`](provenance.py) | Measure a stream's simulator runtime and compare it with the supported one. |
| [`runtime_reference.json`](runtime_reference.json) | Pinned VLA-Eval, simulator, MuJoCo, and client identities used to check LIBERO-Pro and both RoboCasa runtime profiles. |
| [`worker.py`](worker.py) | Run one native robotics task stream in its isolated simulator Python runtime. |

## Domain contract and usage

- The adapter validates inputs, starts the isolated simulator interpreter, and streams native episode evidence.
- Runtime provenance is checked against `runtime_reference.json`; preserve policy inputs, cleanup, and episode identities.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/harness/README.md).

Parent guide: [Robotics environment and policy harnesses](../README.md).
