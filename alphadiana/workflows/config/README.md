# Experiment configuration

The experiment model resolves fields and defaults. The validator checks
supported combinations before a workflow runs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`experiment_config.py`](experiment_config.py) | `deep_merge`: Deep merge *override* into *base* (non-mutating). |
| [`validator.py`](validator.py) | Validate resolved experiment components and supported combinations before execution. |

## Configuration boundary

- `ExperimentConfig` owns parsing, merging, overrides, and resolved values. `ConfigValidator` checks supported component combinations.
- Reject conflicting or unsupported inputs before runtime construction. Keep one authority for each field and its default.
- The public configuration guide owns user-facing syntax; this package owns its executable interpretation.

## Verification

Use [tests for this capability](../../../tests/unit/workflows/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Evaluation workflow composition](../README.md).
