# Cross-sample memory profiles

These AIME profiles configure memory across sampled attempts of a question.
This directory preserves the historical configuration paths.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime2026_openclaw_qwen35_27b.yaml`](aime2026_openclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 openclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_opencode_qwen35_27b.yaml`](aime2026_opencode_qwen35_27b.yaml) | Experiment recipe: aime2026 opencode qwen35 27b; inspect its benchmark, agent, and runtime inputs. |
| [`aime2026_zeroclaw_qwen35_27b.yaml`](aime2026_zeroclaw_qwen35_27b.yaml) | Experiment recipe: aime2026 zeroclaw qwen35 27b; inspect its benchmark, agent, and runtime inputs. |

## Compatibility path ownership

- This folder preserves published paths. The matching [canonical experiment owner](../../../experiments/micro_runs/Memory/cross_sample/README.md) owns new recipes and detailed reproduction instructions.
- Edit canonical YAML, then run `python scripts/validation/sync_experiment_configs.py --write` from the repository root.
- Run the same command with `--check` to verify byte identity. Keep Tool/Skill paper comparisons and the Memory extension labeled separately.

Parent guide: [Memory extension (not a paper micro table)](../README.md).
