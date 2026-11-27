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

## Freeze and run from a checkout

The `scripts` package is repository tooling and is not installed in the Diana
wheel. From the repository root, select absolute paths for the deployment JSON
and a new evidence directory, then freeze before running:

```bash
python -m scripts.validation.serving_workload freeze \
  --protocol configs/validation/serving_workload_mac.json \
  --deployment /absolute/deployment.json --output /absolute/new-evidence
python -m scripts.validation.serving_workload run --output /absolute/new-evidence
```

The deployment must meet the native macOS admission checks in `protocol.py`.
Freeze binds source/runtime/asset hashes. Run uses those frozen inputs and
retains dispatches, terminal outcomes, SSE timing, and supported process metrics.
Unsupported telemetry stays unavailable.

Parent guide: [Operator and migration validation](../README.md).
