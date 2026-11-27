# Robotics benchmarks

Start with the [benchmark guide](robotics.md) for prepared task catalogs,
harnesses and episode scorers. [General baselines](robotics-general-baselines.md)
documents the Vanilla model and Pi coding agent baselines on the default's robot
tools, and the optional low-level direct-control lower bound on served Apollo
episodes.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`robotics-general-baselines.md`](robotics-general-baselines.md) | The general baselines answer one question: how far does a general agent get on the same robot tools and infrastructure as our method, without our method? |
| [`robotics.md`](robotics.md) | The `liberopro` and `robocasa` benchmarks load task catalogs on CPU. |

## Verification

Use [the affected capability tests](../../../../tests/unit/benchmarks/test_robotics_catalog_authority.py).

Parent guide: [Robotics guides](../README.md).
