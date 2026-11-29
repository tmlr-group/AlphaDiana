# Within-task memory profiles

These AIME profiles configure memory scoped to the current task.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | `aime` tasks with `openclaw`; scorer `numeric`; memory `intra_task`. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | `aime` tasks with `opencode`; scorer `numeric`; memory `intra_task`. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | `aime` tasks with `zeroclaw`; scorer `numeric`; memory `intra_task`. |

## State reset boundary

- These three AIME/Qwen harness profiles retain state only within the current work item. The next work item starts clean.
- Keep the reset boundary visible in saved evidence when comparing a resumed run.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
