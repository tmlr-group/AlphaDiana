# Cross-sample memory profiles

These AIME profiles configure memory across sampled attempts of a question.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | `aime` tasks with `openclaw`; scorer `numeric`; memory `cross_sample`. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | `aime` tasks with `opencode`; scorer `numeric`; memory `cross_sample`. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | `aime` tasks with `zeroclaw`; scorer `numeric`; memory `cross_sample`. |

## State reset boundary

- Samples for one task share state. The next task starts clean.
- Resume may skip fully completed task groups. A partially sampled task cannot resume because its native state is unavailable; use a new `run_id`.
- Stateful runs use one effective worker and require `task_retries: 0`. Samples sharing state are not independent trials.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
