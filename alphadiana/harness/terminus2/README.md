# Terminus 2 adapter

Submit terminal tasks and translate the job's saved results into the common
evaluation response.

- [evidence.py](evidence.py) reads saved Terminus ATIF trajectories and attributes
  terminal feedback to command batches. It does not start Harbor.
- [Pi Harbor evidence](../pi/harbor_evidence.py) owns the separate Pi trial format.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Optional native Harbor terminus-2 adapter, with one job per task attempt. |
| [`evidence.py`](evidence.py) | Read saved ATIF trajectories, validate task identity and project native event batches. |
| [`job.py`](job.py) | Run an upstream Harbor job with an explicit pre-verifier snapshot hook. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
