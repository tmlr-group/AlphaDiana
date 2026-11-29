# MMMU-Pro

MMMU-Pro evaluates multimodal multiple-choice reasoning on `MMMU/MMMU_Pro`. The
macro configs select the image-backed `vision` subset (`test` split) and score
with `exact_match`.

## Prerequisites

Run from the repository root:

```bash
# Plain package installation; ROCK users instead use scripts/activate.sh.
source .venv/bin/activate

export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

For OpenRouter, set `OPENAI_BASE_URL=https://openrouter.ai/api/v1` and an
OpenRouter model and key (for example `qwen/qwen3.5-27b`, or the image-capable
`nvidia/nemotron-nano-12b-v2-vl:free`).

For ROCK-backed configurations (OpenClaw, ZeroClaw), check service health:

```bash
python -m alphacore_cli.evaluation.commands env
```

## Supported modes

All four modes are supported for smoke/debug runs.

| Mode | Config | Execution |
|---|---|---|
| `direct_llm` | `configs/experiments/macro_runs/mmmu_pro_directllm_qwen35_27b.yaml` | Direct endpoint call |
| `openclaw` | `configs/experiments/macro_runs/mmmu_pro_openclaw_qwen35_27b.yaml` | ROCK sandbox |
| `opencode` | `configs/experiments/macro_runs/mmmu_pro_opencode_qwen35_27b.yaml` | Docker controller |
| `zeroclaw` | `configs/experiments/macro_runs/mmmu_pro_zeroclaw_qwen35_27b.yaml` | ROCK sandbox, in-sandbox ZeroClaw CLI |

## Data configs

| `data_config` | Content |
|---|---|
| `standard (4 options)` | Text with 4 options (loader default) |
| `standard (10 options)` | Text with 10 options |
| `vision` | Image-backed questions |

- Use `data_config: "vision"` in any full config so it matches the image-backed
  smoke path rather than a text-only variant.
- The Hugging Face `vision` subset exposes a singular `image` field; AlphaDiana
  normalizes it into `image_1` PNG task attachments before handing the task to
  the agent.
- With a local Hugging Face snapshot, check that the selected subset directory
  contains actual data files. A snapshot with only `README.md`, `.gitattributes`
  and empty subset directories fails at load time with `DataFilesNotFoundError`.

## Smoke and full runs

Each mode's smoke validates and then runs one task:

```bash
CONFIG=configs/experiments/macro_runs/mmmu_pro_directllm_qwen35_27b.yaml  # or openclaw/opencode/zeroclaw
python -m alphacore_cli.evaluation.commands validate "$CONFIG"
python -m alphacore_cli.evaluation.commands run "$CONFIG" \
  -o run_id=mmmu_pro_smoke \
  -o benchmark.config.data_config=vision \
  -o benchmark.config.max_tasks=1 -o num_samples=1
```

Choose an unused `run_id` for each fresh smoke. For a full run, remove
`max_tasks` and keep `data_config: "vision"`.

The `vision` loader is front-loaded: it converts every dataset image to PNG bytes
before returning the task list. A full run can therefore spend several minutes at
high CPU (about 1.6 GiB RSS observed) with no task JSONs while still active. Do
not classify a full run as stalled until this preload phase is ruled out.

## OpenCode

- The config uses Docker controller isolation. Build
  `alphadiana/tb2-opencode-controller:latest` first if it is not present (see the
  [OpenCode harness guide](../harnesses/opencode.md)). For debugging only,
  override `-o agent.config.controller_mode=host`.
- A provider or tool-choice error body is never scored as an answer; it is
  recorded as an explicit provider error.
- A normal image-backed record carries `metadata.transport=opencode_cli_container`
  and `metadata.num_attachments=1`.
- For OpenRouter, add `-o agent.config.model_name=qwen/qwen3.5-27b` and
  `-o agent.config.model=custom/qwen/qwen3.5-27b`.

## OpenClaw

- Requires healthy ROCK services.
- An initial empty-body `http proxy failed` is retried automatically.
- Some rows can keep free-form answers or `metadata.partial_reasoning_only=true`
  instead of a clean option letter.

## ZeroClaw

The benchmark smoke is documented only for sandboxed execution: ROCK sandbox,
in-sandbox ZeroClaw CLI, `data_config: "vision"`, `max_tasks: 1`.

```bash
bash install/setup/start_zeroclaw.sh
source scripts/rock_env.sh
```

Then validate and run as in [Smoke and full runs](#smoke-and-full-runs). Image
rows need no extra override:

1. AlphaDiana uploads the attachments into the sandbox workspace (for example
   `attachments/image_1.png`).
2. It appends `[IMAGE:<absolute sandbox path>]` markers to the prompt.
3. It runs the stock `zeroclaw agent` CLI there; the record carries
   `metadata.transport=zeroclaw_cli_sandbox`.

The older `disable_tools=true` / `rock-proxy-fallback-no-tools` workaround is not
recommended. When the path fails, the task record keeps explicit failure metadata
such as `metadata.failure_reason=empty_response` or `provider_error`.

## Result locations

The configs use `output_dir: ./results`:

| Path | Content |
|---|---|
| `./results/<run_id>.jsonl` | Canonical records |
| `./results/<run_id>/tasks/<task_id>.json` | Task views |
| `./results/<run_id>/artifacts/` | Artifacts |

## Podman multimodal readiness helper

> [!CAUTION]
> This helper is not current release evidence. The release configs select ROCK
> for OpenClaw/ZeroClaw and Docker for OpenCode, while the helper's audit requires
> `metadata.container_engine=podman`. Align its configs and audit before relying
> on it.

`scripts/validation/run_podman_mmmu_pro_readiness.sh` runs an opt-in
`validate -> preflight -> pilot -> audit` matrix for OpenClaw, ZeroClaw and
OpenCode on three deterministic `vision` rows (`mmmu_pro_test_History_1`,
`mmmu_pro_test_Art_113`, `mmmu_pro_validation_Design_19`). It selects the
`mmmu_pro_*_qwen35_27b.yaml` configs and adds a one-task override.

```bash
export PODMAN_MMMU_PRO_MAX_TOKENS=8192
export PODMAN_MMMU_PRO_ENABLE_THINKING=1
export PODMAN_MMMU_PRO_VLM_IMAGE_URL=https://qianwen-res.oss-accelerate.aliyuncs.com/Qwen3.5/demo/RealWorld/RealWorld-04.png
export HF_HOME="${HF_HOME:-$HOME/.cache/huggingface}"
export HF_DATASETS_CACHE="${HF_DATASETS_CACHE:-$HF_HOME/datasets}"
export PODMAN_MMMU_RUN_PREFIX=podman_mmmu_pro_$(date +%Y%m%d_%H%M%S)

bash scripts/validation/run_podman_mmmu_pro_readiness.sh all
```

- The preflight runs inside Podman, keeps thinking mode on, uses at least 8192
  output tokens, and checks both remote `image_url` and
  `data:image/png;base64` inputs.
- The audit gates infrastructure readiness, not accuracy: all 9 task rows must be
  written with `metadata.container_engine=podman`, image proof, logs and
  artifacts, and no text-only fallback or provider VLM rejection.
- It does not run a full MMMU-Pro sweep or change the default runtime.
