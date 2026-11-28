# AIME

Use the [prepared dataset manifest](#run-from-a-prepared-dataset-manifest) to
reproduce AIME 2026 task content and IDs with `integer_answer` scoring. The
[DirectLLM quick start](../getting-started/quick-start.md) and the macro configs
use `benchmark.name: aime` with `numeric` scoring. The runner requires an
explicit `scorer.name` for either protocol.

## Prerequisites

Run from the repository root:

```bash
# Plain package installation; ROCK users instead use scripts/activate.sh.
source .venv/bin/activate

export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
export HF_HOME=/path/to/writable/hf
export HF_DATASETS_CACHE=$HF_HOME/datasets
export HUGGINGFACE_HUB_CACHE=$HF_HOME/hub
```

The checked-in macro configs all cover AIME 2026; the year is part of the
evaluation contract.

## Supported Modes

| Mode | Status | Config |
|---|---|---|
| `direct_llm` | AIME 2026 macro config | `configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml` |
| `openclaw` | AIME 2026 macro config | `configs/experiments/macro_runs/aime2026_openclaw_qwen35_27b.yaml` |
| `opencode` | Historical requested protocol; adapt before current validation | `configs/experiments/macro_runs/aime2026_opencode_qwen35_27b.yaml` |
| `zeroclaw` | AIME 2026 macro config | `configs/experiments/macro_runs/aime2026_zeroclaw_qwen35_27b.yaml` |

The opt-in [Podman runtime runbook](../harnesses/podman-runtime-readiness.md) covers the separate
scale-readiness configs for ZeroClaw, OpenCode, and OpenClaw.

The historical OpenCode YAML includes `agent.config.presence_penalty`, which the
current OpenCode adapter rejects. To run a current variant, copy that YAML to a
new path, remove the unsupported field, and assign an unused `run_id`. Validate
the copy before execution. The removed setting is not enforced; retain the
original YAML and record this protocol change with the new run.

## Run a checked-in smoke

Validate the selected year/config pair, then run it:

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/macro_runs/aime2026_zeroclaw_qwen35_27b.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/aime2026_zeroclaw_qwen35_27b.yaml \
  -o run_id=aime2026_zeroclaw_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

Start ROCK and export its URLs first as described in the
[ZeroClaw harness guide](../harnesses/zeroclaw.md). The generic ZeroClaw harness
requires a live sandbox/container session.

The macro YAMLs select the full AIME 2026 split. Use
`-o benchmark.config.max_tasks=1` for a first smoke, then remove the override
only after reviewing the model, sample count, output directory, and concurrency.

## Run from a prepared dataset manifest

Use this recipe to reproduce the dataset content and task IDs. It uses the
prepared AIME protocol with `integer_answer` scoring. Use the macro configurations
above when comparing against runs that used the legacy numeric scoring protocol.

```bash
prepared_root="${ALPHAAPOLLO_DATA_DIR:-$HOME/.alphaapollo/data_preprocess}"
python -m alphacore_cli.evaluation.data_prepare_aime \
  --data-source MathArena/aime_2026 \
  --revision d61f486805306e6e6b5913504c07763a99e1b112 \
  --dataset-name aime2026_frozen --dataset-version v1 \
  --splits train --format jsonl --output-root "$prepared_root"

alphadiana validate configs/examples/aime2026_prepared.yaml \
  -o "benchmark.config.root=$prepared_root"
alphadiana run configs/examples/aime2026_prepared.yaml \
  -o "benchmark.config.root=$prepared_root"
```

Keep the manifest and its dataset files together. The reader checks the
manifest-defined files before constructing the tasks. Keep the evaluator's
answer-bearing files within the evaluation environment.

## Evidence

This release branch intentionally excludes `results/`, `logs/`, and the
reviewer-facing `context/` archive. It therefore does not publish a dated AIME
support or accuracy claim. Treat any run ID mentioned outside this checkout as
a provenance pointer until its task JSON list (`data[0]`), raw log, trajectory,
and provider/logprob artifacts are available together.
