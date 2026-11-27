# Terminal-Bench 2 evaluation

Load terminal tasks, replay saved attempts and score them using verifier
results.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | TerminalBench-2 benchmark loader — loads tasks from local directory. |
| [`replay.py`](replay.py) | Explicit verifier replay from immutable, locally retained task images. |
| [`scorer.py`](scorer.py) | TerminalBench-2 binary scorer — pass/fail from reward.txt string value. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
