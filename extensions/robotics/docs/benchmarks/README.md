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

## Companion packaging and entry points

- The `alphadiana-robotics` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../../README.md) and the [installation availability guide](../../../../docs/getting-started/installation.md) before selecting a live profile.
- Keep user procedures here and link implementation ownership through the companion source READMEs. Preserve protocol and private-reference boundaries.

## Verification

Start with [robotics preparation tests](../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robotics guides](../README.md).
