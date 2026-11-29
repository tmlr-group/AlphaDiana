# Math catalog fixture trees

These miniature AlgoTune and Horizon Math directories reproduce the input
layouts used by catalog tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`algotune/`](algotune/README.md) | Mirror the upstream catalog folder so the prepare code can discover and load a local example task. |
| [`horizon_math/`](horizon_math/README.md) | The fixture supplies a small problem and baseline catalog plus the evaluation script expected by the preparation code. |

Parent guide: [Math preparation tests](../README.md).
