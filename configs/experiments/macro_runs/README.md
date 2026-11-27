# Macro runs

The Qwen3.5-27B matrix below uses `<benchmark>_<harness>_qwen35_27b.yaml`
profiles, normally with one sample and one worker. Two additional profiles use
different naming or runtime selections:

| Profile | Selection and prerequisites |
| --- | --- |
| [`math_optimization_opencode.yaml`](math_optimization_opencode.yaml) | OpenCode with the prepared math-optimization pack and its candidate/verifier runtime. |
| [`terminal_bench2_pi_harbor.yaml`](terminal_bench2_pi_harbor.yaml) | Pi through Harbor, pinned to `luna-local/gpt-5.6-luna`; requires the declared Harbor dataset and runtime. |

| Benchmark | DirectLLM | OpenClaw | OpenCode | ZeroClaw |
| --- | :---: | :---: | :---: | :---: |
| AIME 2026 | ✓ | ✓ | ✓ | ✓ |
| GPQA-Diamond | ✓ | ✓ | ✓ | ✓ |
| HLE | ✓ | ✓ | ✓ | ✓ |
| IMO AnswerBench | ✓ | ✓ | ✓ | ✓ |
| MMMU-Pro | ✓ | ✓ | ✓ | ✓ |
| SWE-bench Verified | — | ✓ | ✓ | ✓ |
| Terminal-Bench 2 | — | ✓ | ✓ | ✓ |

DirectLLM is omitted for SWE-bench and Terminal-Bench because those benchmarks require an interactive coding/terminal harness.

## Quick smoke

From the repository root:

```bash
source scripts/activate.sh
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY

alphadiana validate configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  -o benchmark.config.max_tasks=1
alphadiana run configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  -o run_id=smoke_macro_aime_directllm \
  -o benchmark.config.max_tasks=1 --redo-all
```

For OpenClaw, also export a strong `OPENCLAW_GATEWAY_TOKEN`. For OpenCode, ensure its controller image is present on the execution host. OpenClaw and ZeroClaw require their runtime images and a reachable ROCK service.

MMMU-Pro requires a vision-capable model endpoint. Terminal-Bench 2 additionally requires `TERMINAL_BENCH2_DIR` and the `TB2_*_RUNTIME_IMAGE` variables. SWE-bench Verified requires its task images and a working Docker/Podman-compatible container runtime. Validate these configs on the actual execution machine.

## Batch launch

After the one-task cells pass, list the desired configs explicitly:

```bash
alphadiana batch \
  configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  configs/experiments/macro_runs/aime2026_openclaw_qwen35_27b.yaml \
  configs/experiments/macro_runs/aime2026_opencode_qwen35_27b.yaml \
  configs/experiments/macro_runs/aime2026_zeroclaw_qwen35_27b.yaml
```

## Campaign manifest exception

`swe_bench_verified_sweagent_qwen35_27b_campaign.yaml` is a campaign manifest, not an `ExperimentConfig`. Use it only with:

```bash
python -m alphacore_cli.evaluation.campaign summary \
  --manifest configs/experiments/macro_runs/swe_bench_verified_sweagent_qwen35_27b_campaign.yaml
```

Do not include that `_campaign.yaml` file in an `alphadiana validate` loop.

## Matrix changes and evidence

- Each ordinary YAML selects one benchmark, harness, and model. `_campaign.yaml` remains the separate rollout-manifest exception.
- Interactive domains intentionally omit unsupported DirectLLM cells. Do not infer support from a similar filename.
- Keep output directories and resolved model/runtime identities with each run. A matrix recipe is not evidence that every cell executed.

Parent guide: [Recorded experiment configurations](../README.md).
