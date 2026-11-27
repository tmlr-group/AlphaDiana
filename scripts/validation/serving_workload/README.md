# Serving workload driver

The driver submits a declared workload, observes server behavior and writes
timing, throughput and test results. Invoke the package through its module
entry point.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`__main__.py`](__main__.py) | Freeze then execute an explicitly bounded native Mac serving protocol. |
| [`metrics.py`](metrics.py) | Descriptive client-visible metrics; failed streams never become fast successes. |
| [`observer.py`](observer.py) | Passive admission and PID/creation-time resource observations. |
| [`protocol.py`](protocol.py) | Freeze source, runtime, assets and settings before dispatching any model request. |
| [`runner.py`](runner.py) | Run the frozen profile with explicit Core lifecycle and real loopback HTTP. |
| [`transport.py`](transport.py) | Retain raw SSE timing and terminal evidence without guessing token counts. |

## Freeze, execute, and inspect

- `protocol.py` freezes/seals inputs; `runner.py` uses Core lifecycle; `transport.py` observes raw SSE timing.
- `observer.py` samples owned processes; `metrics.py` computes descriptive aggregates over retained outcomes.
- Use the documented freeze command before run. Supply absolute deployment inputs, a supported native macOS host, and a fresh output directory.
- Keep source/runtime/asset hashes consistent. Retain all terminal outcomes and report unsupported telemetry as unavailable.

Parent guide: [Operator and migration validation](../README.md).
