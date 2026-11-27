# Cross-task memory profiles

These AIME profiles configure memory carried across tasks within an
experiment.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | `aime` tasks with `openclaw`; scorer `numeric`; memory `cross_task`. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | `aime` tasks with `opencode`; scorer `numeric`; memory `cross_task`. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | `aime` tasks with `zeroclaw`; scorer `numeric`; memory `cross_task`. |

## State reset boundary

- State accumulates across tasks within one sequential run. Task order is part of the experiment.
- Partial cross-task runs cannot resume: the runner cannot reconstruct the accumulated native state. Start a fresh run with a new `run_id`.
- Stateful runs use one effective worker and require `task_retries: 0`.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
