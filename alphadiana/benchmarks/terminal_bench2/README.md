# Terminal-Bench 2 evaluation

Load terminal tasks, replay saved attempts and score them using verifier
results.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | TerminalBench-2 benchmark loader — loads tasks from local directory. |
| [`replay.py`](replay.py) | Explicit verifier replay from immutable, locally retained task images. |
| [`scorer.py`](scorer.py) | TerminalBench-2 binary scorer — pass/fail from reward.txt string value. |

Preparation, configuration, and runtime prerequisites: [benchmark guide](../../../docs/benchmarks/terminal-bench-2.md).

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
