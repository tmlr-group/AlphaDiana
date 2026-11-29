# Validation driver assets

The C++ DFS baseline provides a local submission for the ALE-Bench validation
path.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`ahc027_dfs.cpp`](ahc027_dfs.cpp) | DFS candidate submission compiled during the native AHC027 qualification workflow. |

## Fixture interpretation

- `ahc027_dfs.cpp` is a constructed deterministic DFS baseline for official ALE judge replay.
- Use it to check evaluator transport and replay. It is not captured model output or evidence of benchmark quality.

Parent guide: [Operator and migration validation](../README.md).
