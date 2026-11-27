# SkySynth KVStore benchmark

[benchmark.py](benchmark.py) loads the pinned KVStore tasks and prepares their
public inputs. [scorer.py](scorer.py) scores the original selected tests.

The [Auditor example profiles](../../../configs/examples/auditor/README.md)
select this benchmark and its scorer.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | Load frozen SkySynth-format tasks without exposing evaluator-private sources. |
| [`scorer.py`](scorer.py) | Score only the task's selected original tests, independently of audit findings. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
