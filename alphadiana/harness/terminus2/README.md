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

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
