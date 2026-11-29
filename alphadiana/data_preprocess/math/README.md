# Math and optimization preparation

Catalog and task preparation write the normalized inputs used by ALE-Bench,
AlgoTune and Horizon Math evaluations. AIME preparation writes public/private
prepared datasets through the shared SDK; its published root import remains supported.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime.py`](aime.py) | Normalize AIME rows, integer answers, source identities and provenance. |
| [`horizon_math/`](horizon_math/README.md) | `qualification.json` contains the reviewed status, disposition, notes, original public problem source and verifier path for all 136 tasks. |
| [`ale_bench.py`](ale_bench.py) | Load an external ALE-Bench dataset into public Math task data. |
| [`algotune.py`](algotune.py) | Project an official AlgoTune checkout onto public Math task data. |
| [`prepare.py`](prepare.py) | Load official Math catalogs and write public datasets with provenance. |
| [`task.py`](task.py) | Public Math benchmark data, independent of execution and workflow records. |

## Preparation contract

- Dataset preparation is usable independently of evaluation registries and native agent runtimes.
- The owning preparer binds declared sources, row identities, splits, and public/private projections before evaluation.
- Keep source provenance and prepared schema identities stable; change them through the existing preparation entry point.
- See [the prepared dataset SDK](../README.md) for executable usage and data contracts.

## Verification

Use [tests for this capability](../../../tests/unit/data_preprocess/math/README.md) to select affected tests.

Parent guide: [Prepared dataset SDK](../README.md).
