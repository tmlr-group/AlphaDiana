# `_robotics` internal implementation package

Private implementation modules backing the stable
[`robotics.py`](../robotics.py) facade. Public callers should import from
`alphadiana.integrations.apollo.robotics`.

## Module map

- [`__init__.py`](__init__.py): package marker and `facade_attr` late lookup for facade monkeypatch seams.
- [`config.py`](config.py): option constants, attempt label validation, `validate_config`, and experiment-level validation rules.
- [`evidence.py`](evidence.py): `expected_episode` task projection, `verified_episode` Apollo readback validation, and RoboDojo official exclusion detection.
- [`worker.py`](worker.py): `_Worker` process-group and `rdsim_launch` teardown, failure reason classification, kill-time evidence audit, artifact manifest capture, and protocol/execution error types.
- [`agent.py`](agent.py): `ApolloRoboticsAgent` orchestration plus `ApolloDirectVLAAgent` and `ApolloRoboticsReplayAgent` driver subclasses.
- [`scoring.py`](scoring.py): `unscored_score`, `ApolloRoboticsScorer`, and `ApolloDirectVLAScorer` / `ApolloRoboticsReplayScorer` driver subclasses.
- [`summary.py`](summary.py): `robotics_attempts` attempt splitting and `robotics_summary` outcome/process-metric aggregation.

## Dependency DAG

```text
__init__.py, config.py, summary.py
        │
        ├── evidence.py ──► __init__.py
        ├── worker.py   ──► __init__.py, config.py, evidence.py
        ├── scoring.py  ──► __init__.py, evidence.py
        └── agent.py    ──► __init__.py, config.py, evidence.py, worker.py
```

No module under `_robotics/` imports `robotics.py`.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Apollo robotics episode orchestration and registered driver agents. |
| [`config.py`](config.py) | Configuration and attempt validation for Apollo robotics adapters. |
| [`evidence.py`](evidence.py) | Task protocol projection and verified Apollo native evidence readback. |
| [`scoring.py`](scoring.py) | Native evidence scoring and registered Apollo robotics scorers. |
| [`summary.py`](summary.py) | Attempt splitting and robotics outcome/process-metric summaries. |
| [`worker.py`](worker.py) | Worker process teardown, failure classification, and error types. |

## Domain contract and usage

- Keep callers on `alphadiana.integrations.apollo.robotics`; private modules implement the documented dependency graph.
- Preserve facade monkeypatch seams, slot ownership, and native cursor behavior when changing implementation modules.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Apollo robotics providers](../README.md).
