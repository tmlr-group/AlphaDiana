# HLE

HLE evaluates multiple-choice Humanity's Last Exam tasks from `cais/hle`. The
macro configs select the `test` split filtered to `answer_types: [multipleChoice]`
and score with `exact_match`, so the final answer must be one of the options.
Other HLE answer types are not part of this scoring path.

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

`cais/hle` is gated on Hugging Face. Request access, then use the official Hub
with your token:

```bash
unset HF_ENDPOINT HF_HUB_DISABLE_IMPLICIT_TOKEN
export HF_TOKEN=hf_...
```

- A locally cached dataset loads without `HF_TOKEN`.
- `benchmark.config.dataset` may also point at a complete local Hugging Face
  snapshot directory (tested with the OpenCode Docker controller).

## Supported modes

| Mode | Config |
|---|---|
| `direct_llm` | `configs/experiments/macro_runs/hle_directllm_qwen35_27b.yaml` |
| `opencode` | `configs/experiments/macro_runs/hle_opencode_qwen35_27b.yaml` |
| `openclaw` | `configs/experiments/macro_runs/hle_openclaw_qwen35_27b.yaml` |
| `zeroclaw` | `configs/experiments/macro_runs/hle_zeroclaw_qwen35_27b.yaml` |

## Smoke and full runs

1. Smoke first: add `-o benchmark.config.max_tasks=1` (and `-o num_samples=1`)
   with a fresh `run_id`.
2. Review the model, output, timeout, and concurrency settings.
3. Remove the `max_tasks` override to run the full `multipleChoice` subset.

## Image attachments

HLE is multimodal. The loader attaches a row's image as `image_1`:

- `data:image/...;base64,...` images are decoded; PIL images are re-encoded as PNG.
- Rows with `image: ""` are ordinary no-attachment questions.
- URL images are not implemented and fail the load.

The first scoreable `multipleChoice` rows (`hle_1`, `hle_11`, `hle_13`) carry no
image. To probe the image path, select image-backed rows, for example
`benchmark.config.dataset_indices: [53, 98, 111]`.

## DirectLLM

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/hle_directllm_qwen35_27b.yaml \
  -o run_id=hle_directllm_smoke -o benchmark.config.max_tasks=1
```

`direct_llm` captures logprobs by default. For a local vLLM Qwen run, use the same
config and keep a bounded selection for the first smoke.

## OpenCode

Build the controller image once:

```bash
docker build --network host \
  -f alphadiana/harness/opencode/deploy/Dockerfile.controller \
  -t alphadiana/tb2-opencode-controller:latest .
```

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/hle_opencode_qwen35_27b.yaml \
  -o run_id=hle_opencode_smoke -o benchmark.config.max_tasks=1
```

- The configs use Docker controller isolation. For debugging only, override
  `-o agent.config.controller_mode=host`.
- The macro config keeps `timeout: 1800` so visible model output can reach scoring.
- A provider error body is never scored as an answer: the record has
  `score_status=provider_error` and `predicted=null`.
- Logprob capture works with `agent.config.capture_logprobs=true` and
  `agent.config.top_logprobs=20`; it writes matching float and int16 logprob
  sidecars. Image attachments are preserved under
  `artifacts/<task_id>/workspace/attachments/image_1.png.base64`.

The controller image build and caveats are in the
[OpenCode harness guide](../harnesses/opencode.md).

## OpenClaw

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/hle_openclaw_qwen35_27b.yaml \
  -o run_id=hle_openclaw_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

- Responses can take several minutes after the gateway returns HTTP 200. Wait for
  artifact collection and result writing before classifying the run as stuck.
- An initial empty-body `http proxy failed` is retried automatically.
- Some models return partial reasoning or free-form text instead of an option
  letter; the record keeps `metadata.partial_reasoning_only=true` or the free-form
  prediction. This is model/harness quality, not a silent runner failure.

## ZeroClaw

Unlike the AIME quickstart in the root `README.md`, a benchmark smoke counts only
when the task executes inside a ROCK sandbox, so do not clear
`agent.config.rock_image`.

Start ROCK first. If another worktree is already using ROCK, edit
`scripts/.rock_ports.env` before startup so this worktree gets isolated
admin/proxy/redis/ray ports.

```bash
bash install/setup/start_zeroclaw.sh
source scripts/rock_env.sh

python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/hle_zeroclaw_qwen35_27b.yaml \
  -o run_id=hle_zeroclaw_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

Text and image rows use the same path, with no extra override:

1. AlphaDiana uploads each attachment into the sandbox workspace under
   `attachments/`.
2. It appends an `[IMAGE:<absolute sandbox path>]` marker to the prompt and
   mentions the attachment in the task.
3. It runs the stock `zeroclaw agent` CLI in the sandbox; the record carries
   `metadata.transport=zeroclaw_cli_sandbox`.

The older `disable_tools=true` workaround is not recommended. When ZeroClaw fails,
the task record keeps an explicit `metadata.failure_reason` such as
`empty_response` or `provider_error`.
