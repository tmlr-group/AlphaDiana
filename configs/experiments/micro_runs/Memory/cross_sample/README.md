# Cross-sample memory profiles

These AIME profiles configure memory across sampled attempts of a question.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 openclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | Experiment recipe: aime2026 opencode qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 zeroclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |

## State reset boundary

- Samples for one task share state. The next task starts clean.
- Preserve sample order and state during resume; samples sharing memory are not independent trials.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
