# Within-task memory profiles

These AIME profiles configure memory scoped to the current task.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 openclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | Experiment recipe: aime2026 opencode qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 zeroclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |

## State reset boundary

- These three AIME/Qwen harness profiles retain state only within the current work item. The next work item starts clean.
- Keep the reset boundary visible in saved evidence when comparing a resumed run.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
