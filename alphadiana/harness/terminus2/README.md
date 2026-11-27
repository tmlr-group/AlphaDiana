# Terminus 2 adapter

Submit terminal tasks and translate the job's saved results into the common
evaluation response.

- [Harbor evidence](../../results/harbor.py) reads saved Terminus ATIF trajectories
  and attributes terminal feedback to command batches. The historical
  `alphadiana.results.harbor` module also reads saved Pi evidence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Optional native Harbor terminus-2 adapter, with one job per task attempt. |
| [`job.py`](job.py) | Run an upstream Harbor job with an explicit pre-verifier snapshot hook. |

## Adapter contract and prerequisites

- Use the registered adapter through Diana composition or a validated configuration. Follow the [harness catalog](../../../docs/harnesses/README.md) for its runtime prerequisites.
- This adapter owns invocation and projection of actual runtime evidence. Keep shared lifecycle/transport behavior in the existing native or environment owner.
- Preserve process/container ownership, cancellation, and cleanup. Protected evaluator references must not enter subject inputs.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
