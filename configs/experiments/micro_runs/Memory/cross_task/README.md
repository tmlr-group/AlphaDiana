# Cross-task memory profiles

These AIME profiles configure memory carried across tasks within an
experiment.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 openclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | Experiment recipe: aime2026 opencode qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 zeroclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |

## State reset boundary

- State accumulates across tasks within one sequential run. Task order is part of the experiment.
- Preserve that order and the saved state on resume. A fresh state store defines a different execution.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
