# Math optimization benchmark

Task packaging, worker routing, candidate evaluation and scoring live here.
The license and notice describe the upstream assets.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_worker_cli.py`](_worker_cli.py) | Fixed exported-task evaluator protocol; requires no Alpha application. |
| [`benchmark.py`](benchmark.py) | Load exported math task packs using Diana's existing container contract. |
| [`evaluate.py`](evaluate.py) | Bounded candidate execution and raw-metric reports inside a task container. |
| [`LICENSE`](LICENSE) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`mesh.py`](mesh.py) | Non-obtuse geometry, adapted from AlphaApollo 9d9fc055 (Apache-2.0). |
| [`NOTICE.md`](NOTICE.md) | The mesh and warehouse generators and mesh angle calculation are adapted from release-owner/AlphaApollo, commit 9d9fc055be2ea02c7867e56c8726e5b9c96dc0ac, licensed under Apache-2.0: |
| [`pack.py`](pack.py) | Export two fixed 1000-scale tasks to Diana's existing TB2 container format. |
| [`routing.py`](routing.py) | Warehouse MAPF generator adapted from AlphaApollo 9d9fc055 (Apache-2.0). |
| [`scorer.py`](scorer.py) | Persist raw optimization metrics; the legacy scalar is completion only. |

## Using and changing this adapter

- Select the registered benchmark through public composition or a validated recipe. Prepare its documented dataset/runtime inputs first.
- Keep task IDs, public prompts, private references, and scorer semantics bound to the same declared protocol.
- Use [the benchmark catalog](../../../docs/benchmarks/README.md) for supported profiles and preparation procedures.

## Verification

Use [tests for this capability](../../../tests/unit/benchmarks/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Benchmark task contracts](../README.md).
