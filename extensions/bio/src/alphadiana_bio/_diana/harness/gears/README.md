# GEARS adapter

Read the task settings for the GEARS harness and return candidate output
through Diana's agent interface.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Native AlphaDiana GEARS agent using an enhanced semantic contract. |

## Domain contract and usage

- The native GEARS adapter shares its semantic binding with the benchmark and scorer.
- Prepare declared data/model inputs before execution and preserve those identities with the result.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/benchmarks/test_gears_pipeline_cpu.py).

Parent guide: [Bio agent providers](../README.md).
