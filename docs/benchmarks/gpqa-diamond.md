# GPQA-Diamond

GPQA-Diamond evaluates expert-level science multiple-choice questions from
`fingertap/GPQA-Diamond`.

## Prerequisites

Run from the repository root:

```bash
# Plain package installation; ROCK users instead use scripts/activate.sh.
source .venv/bin/activate

export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

For ROCK-backed configurations only, check service health:

```bash
python -m alphacore_cli.evaluation.commands env
```

`HF_TOKEN` is optional for this dataset, but setting it avoids anonymous Hub
rate limits.

## Supported Modes

| Mode | Status | Smoke / Debug Config |
|---|---|---|
| `direct_llm` | smoke/debug supported | `configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml` |
| `openclaw` | smoke/debug supported | `configs/experiments/macro_runs/gpqa_openclaw_qwen35_27b.yaml` |
| `opencode` | smoke/debug supported | `configs/experiments/macro_runs/gpqa_opencode_qwen35_27b.yaml` |
| `zeroclaw` | smoke/debug supported | `configs/experiments/macro_runs/gpqa_zeroclaw_qwen35_27b.yaml` |

## Full Run

The checked-in macro configs select the full GPQA-Diamond split. Add
`-o benchmark.config.max_tasks=1` for smoke validation; omit that override only
after reviewing the model contract, output location, and concurrency.

## DirectLLM

Config: `configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml`

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml \
  -o benchmark.config.max_tasks=1 -o num_samples=1
```

## OpenClaw

Config: `configs/experiments/macro_runs/gpqa_openclaw_qwen35_27b.yaml`

Sequential `openclaw` benchmark runs now force a fresh ROCK sandbox session per
task so gateway/session state cannot leak across questions. Current main also
skips the OpenClaw chat-completions warmup by default on benchmark runs because
that warmup could contaminate the first question's default session.

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/macro_runs/gpqa_openclaw_qwen35_27b.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/gpqa_openclaw_qwen35_27b.yaml \
  -o benchmark.config.max_tasks=1 -o num_samples=1
```

## OpenCode

Historical requested protocol: `configs/experiments/macro_runs/gpqa_opencode_qwen35_27b.yaml`.
It includes `agent.config.presence_penalty`, which the current OpenCode adapter
rejects. Copy the YAML to a new path, remove that field, and assign an unused
`run_id`. This is a new protocol variant; the removed setting is not enforced.
Keep the original YAML unchanged and record the difference.

After preparing the copy:

```bash
python -m alphacore_cli.evaluation.commands validate /absolute/path/gpqa-opencode-current.yaml
python -m alphacore_cli.evaluation.commands run /absolute/path/gpqa-opencode-current.yaml \
  -o run_id=gpqa_opencode_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

The checked-in OpenCode benchmark config now uses Docker controller isolation by
default. Build `alphadiana/tb2-opencode-controller:latest` first if it is not
already present. If you need the old host-process path for debugging, override
`-o agent.config.controller_mode=host`.

## ZeroClaw

Config: `configs/experiments/macro_runs/gpqa_zeroclaw_qwen35_27b.yaml`

ZeroClaw benchmark smoke is documented only for sandboxed execution:

- ROCK sandbox
- in-sandbox ZeroClaw CLI
- `max_tasks: 1`

Start ROCK first:

```bash
bash install/setup/start_zeroclaw.sh
source scripts/rock_env.sh
```

Then validate and run:

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/macro_runs/gpqa_zeroclaw_qwen35_27b.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/gpqa_zeroclaw_qwen35_27b.yaml \
  -o run_id=gpqa_zeroclaw_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

## Result Locations

The referenced configs use `output_dir: ./results`. Canonical records are
`./results/<run_id>.jsonl`; task views are
`./results/<run_id>/tasks/<task_id>.json`, and artifacts are
`./results/<run_id>/artifacts/`. Choose an unused run ID for each fresh smoke.
