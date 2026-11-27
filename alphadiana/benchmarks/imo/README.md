# IMO benchmark

Load competition problems and retain their expected answers. The verification
module applies the benchmark's answer checks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | IMO-AnswerBench benchmark loader. |
| [`verify.py`](verify.py) | IMO-AnswerBench scorer with multi-valued answer and symbolic guard. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
