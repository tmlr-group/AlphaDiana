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

The sole `_campaign.yaml` file is intentionally different: it is a SWE-agent rollout manifest consumed by `python -m alphacore_cli.evaluation.campaign`, not by `alphadiana run`. The macro README documents that exception and all external runtime prerequisites.

Use the [current checkout validation commands](../docs/configuration/release-validation.md#validate-the-current-checkout)
to check the configs in this revision. The same page preserves the August 11
release evidence.

Single-task controller commands are documented in [the single-rollout examples](examples/single_rollout/README.md).

Maintain experiment YAML under [`experiments/`](experiments/README.md). See the
[compatibility workflow](experiments/README.md#maintaining-experiment-yaml)
for the historical paths.
Acceptance profiles live in [acceptance/](acceptance/); executable Python examples
live in [../examples/](../examples/README.md).
