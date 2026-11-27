# Configuration map

Release configs are organized by experiment scale or domain. Ordinary YAML files use the same `ExperimentConfig` schema and can be passed to `alphadiana validate`, `alphadiana run`, or `alphadiana batch`.

| Path | Purpose |
| --- | --- |
| `experiments/macro_runs/` | End-to-end benchmark × harness experiments |
| `experiments/micro_runs/` | Paper-aligned Tool/Skill ablations plus a separately labeled Memory extension |
| [`experiments/robotics/`](experiments/robotics/README.md) | Robotics experiments |
| [`experiments/bio/`](experiments/bio/README.md) | Bio experiments, including the GEARS baseline profiles |
| [`experiments/ale_bench/`](experiments/ale_bench/README.md) | ALE-Bench experiments |
| [`experiments/flashinfer_bench/`](experiments/flashinfer_bench/README.md) | FlashInfer run and smoke presets |
| `schema.yaml` | Annotated `ExperimentConfig` reference |
| `PROMPTS.md` | Prompt conventions and public variants |

Start with a one-task DirectLLM run:

```bash
source scripts/activate.sh
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY

alphadiana validate configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  -o benchmark.config.max_tasks=1
alphadiana run configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  -o run_id=smoke_aime_directllm \
  -o benchmark.config.max_tasks=1 --redo-all
```

The filename contract is `<benchmark>_<harness>_<model>.yaml`. Before scaling, use CLI overrides such as `-o benchmark.config.max_tasks=1`, `-o num_samples=1`, and `-o max_concurrent=1`; paper configs may intentionally request more than one sample or worker. Provider settings use `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`, and `OPENAI_API_KEY`; never commit a real key.

Configuration entry points depend on the input shape:

| Input | Entry point |
| --- | --- |
| Ordinary experiment (`agent`, `data`/`benchmark`, `scorer`) | `alphadiana validate`, then `alphadiana compute` or `run` |
| Versioned campaign (`schema_version`, `defaults`, `variants`) | `alphadiana campaign-plan` and `campaign-run` |
| Agent preparation (`agent` only) | `alphadiana prepare-agent` |
| SWE-agent rollout manifest (`models`, `path_templates`) | `python -m alphacore_cli.evaluation.campaign` |
| Frozen serving-workload JSON | `python -m scripts.validation.serving_workload` |

The [example profiles](examples/README.md) and [macro guide](experiments/macro_runs/README.md)
identify these exceptions and their prerequisites.

Use the [current checkout validation commands](../docs/configuration/release-validation.md#validate-the-current-checkout)
to check the configs in this revision. Dated release evidence is retained
separately in the development repository.

Single-task controller commands are documented in [the single-rollout examples](examples/single_rollout/README.md).

Maintain experiment YAML under [`experiments/`](experiments/README.md). See the
[compatibility workflow](experiments/README.md#maintaining-experiment-yaml)
for the historical paths.
Acceptance profiles live in [acceptance/](acceptance/); executable Python examples
live in [../examples/](../examples/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`acceptance/`](acceptance/README.md) | The API profiles define bounded qualification cases for the supported benchmark and provider interface. |
| [`examples/`](examples/README.md) | Runnable examples show Pi, OpenCode and DeepSeek harness configuration, training-capture settings and single-rollout inputs. |
| [`experiments/`](experiments/README.md) | `macro_runs/` retains end-to-end benchmark/harness experiments. |
| [`gears/`](gears/README.md) | These generated YAML files retain the original paths for existing commands. |
| [`macro_runs/`](macro_runs/README.md) | The YAML files here preserve published paths. |
| [`micro_runs/`](micro_runs/README.md) | The YAML files here preserve published paths. |
| [`validation/`](validation/README.md) | The serving workload JSON defines the saved Mac qualification profile used by the workload runner. |
| [`legacy_experiment_paths.txt`](legacy_experiment_paths.txt) | The 73 historical YAML paths mirrored from canonical experiment recipes. |
| [`PROMPTS.md`](PROMPTS.md) | Prompt conventions; executable prompt values remain owned by their YAML profiles. |
| [`schema.yaml`](schema.yaml) | Annotated ExperimentConfig fields, defaults, and component configuration. |

## Selecting and validating a configuration

- Ordinary experiment YAML is parsed by `ExperimentConfig`. `_campaign.yaml` and serving-workload JSON use separate entry points.
- Edit experiment recipes under `experiments/`. Historical macro, micro, and GEARS paths are compatibility copies.
- Resolve environment variables and optional runtime dependencies before execution. Validation alone does not call a model or establish runtime readiness.
- For an authorized smoke run, bound task count, sample count, and concurrency explicitly; full recipes may request substantial resources.

Parent guide: [AlphaDiana repository](../README.md).
