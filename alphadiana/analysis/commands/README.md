# Analysis command adapters

These entry functions expose action-space, behavior-insight and GPQA
trajectory analyses. The analysis packages produce the report content.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`action_space.py`](action_space.py) | Offline action-space analysis operations. |
| [`behavior_insights.py`](behavior_insights.py) | Offline behavior insight analysis operations. |
| [`gpqa_trajectories.py`](gpqa_trajectories.py) | Offline GPQA trajectory analysis operations. |

## Command boundary

- Use `alphadiana.analysis.command_api` for the versioned operation surface. These modules adapt requests to existing analysis owners.
- Keep parsing and output-path handling here; keep measurement semantics and report generation in the owning analysis packages.

## Verification

Use [tests for this capability](../../../tests/unit/analysis/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Saved-run analysis](../README.md).
