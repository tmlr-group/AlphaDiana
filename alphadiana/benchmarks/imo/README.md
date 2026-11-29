# IMO benchmark

Load competition problems and retain their expected answers. The verification
module applies the benchmark's answer checks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`benchmark.py`](benchmark.py) | IMO-AnswerBench benchmark loader. |
| [`verify.py`](verify.py) | IMO-AnswerBench scorer with multi-valued answer and symbolic guard. |

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Benchmark task contracts](../README.md).
