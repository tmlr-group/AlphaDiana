# Validation profiles

The serving workload JSON defines the saved Mac qualification profile used by
the workload runner.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`serving_workload_mac.json`](serving_workload_mac.json) | Frozen four-phase Mac CPU serving qualification protocol, not an ExperimentConfig. |

## Frozen serving qualification

- `serving_workload_mac.json` uses four ordered phases with replica counts `[1, 2, 2, 1]`. Each phase dispatches 24 concurrent client requests.
- The protocol declares budgets, separate probes/autoscaling, and no hidden retries. It is consumed by the serving-workload driver.
- Changing frozen protocol content requires a new protocol identity. Missing telemetry remains explicitly unavailable in reports.

Parent guide: [Configuration map](../README.md).
