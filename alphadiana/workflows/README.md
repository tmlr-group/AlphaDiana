# Evaluation workflow composition

Workflows combine agents, benchmarks, scoring and persistence into runs and
campaigns. Config and setup own input validation and built-in component
registration.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`config/`](config/README.md) | The experiment model resolves fields and defaults. |
| [`setup/`](setup/README.md) | `components.py` explicitly loads built-in capabilities when requested. |
| [`ale_feedback.py`](ale_feedback.py) | Public ALE feedback rounds managed by the Diana runner. |
| [`batch_runner.py`](batch_runner.py) | BatchRunner — run multiple experiment configs sequentially or in parallel. |
| [`campaign.py`](campaign.py) | Versioned campaign plans over existing configurations, runners and artifacts. |
| [`campaign_api.py`](campaign_api.py) | Public campaign selection and script materialization operations. |
| [`campaign_assets.py`](campaign_assets.py) | Freeze explicitly selected prompt/skill inputs before campaign execution. |
| [`flashinfer.py`](flashinfer.py) | Carry a frozen smoke10 into a full run without generating those tasks again. |
| [`rollout_campaign.py`](rollout_campaign.py) | Expand model and path templates into concrete rollout campaign entries and check their inputs. |
| [`progress.py`](progress.py) | Persist in-flight ALE feedback snapshots and update the plain-text run dashboard. |
| [`runner.py`](runner.py) | Main orchestrator for running evaluation experiments. |
| [`single_rollout.py`](single_rollout.py) | Run exactly one AlphaDiana task for an external controller. |
| [`task_dispatcher.py`](task_dispatcher.py) | Task dispatcher for sequential or concurrent task execution. |
| [`termination.py`](termination.py) | Bounded, recorded shutdown of a dispatch on SIGTERM/SIGINT. |
| [`workflow_observation.py`](workflow_observation.py) | Harness-independent clocks; solve timing ends before independent scoring. |

## Execution lifecycle

- Configuration resolves and validates components before Runner starts their side effects.
- Runner coordinates task dispatch, agent invocation, independent scoring, observation, and saved results through their existing owners.
- Campaign planning freezes configuration and selected assets; execution binds the actual task population and runtime.
- Resume reuses existing evidence and state. Preserve task identity, cleanup, and interruption semantics when changing orchestration.

## Verification

Use [tests for this capability](../../tests/unit/workflows/README.md) to select affected tests.

Parent guide: [Package ownership](../README.md).
