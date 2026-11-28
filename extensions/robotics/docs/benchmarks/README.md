# Robotics benchmarks

Start with the [benchmark guide](robotics.md) for prepared task catalogs,
harnesses and episode scorers. [General baselines](robotics-general-baselines.md)
documents the Vanilla model and Pi coding agent baselines on the default's robot
tools, and the optional low-level direct-control lower bound on served Apollo
episodes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robotics-general-baselines.md`](robotics-general-baselines.md) | General RoboDojo baselines (Vanilla model, Pi coding agent) and the low-level direct-control lower bound. |
| [`robotics.md`](robotics.md) | LIBERO-PRO and RoboCasa Direct VLA: running, runtime provenance, task selection, results. |

## Verification

Use [the affected capability tests](../../../../tests/unit/benchmarks/test_robotics_catalog_authority.py).

Parent guide: [Robotics guides](../README.md).
