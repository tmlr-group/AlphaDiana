# IMO-AnswerBench

IMO-AnswerBench evaluates mathematical-answer extraction and scoring on
`Hwilner/imo-answerbench`. Every run is scored with `imo_verify`.

## Prerequisites

Run from the repository root:

```bash
# Plain package installation; ROCK users instead use scripts/activate.sh.
source .venv/bin/activate

export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

For OpenRouter, set `OPENAI_BASE_URL=https://openrouter.ai/api/v1`,
`OPENAI_MODEL_NAME=qwen/qwen3.5-27b`, and your OpenRouter key.

The benchmark loads from the official Hugging Face Hub. If the host cannot reach
`huggingface.co` directly, `imo_answerbench` cannot load until you set a mirror:

```bash
export HF_ENDPOINT=https://hf-mirror.com
export HF_HUB_DISABLE_IMPLICIT_TOKEN=1
```

## Supported modes

| Mode | Config |
|---|---|
| `direct_llm` | `configs/experiments/macro_runs/imo_answerbench_directllm_qwen35_27b.yaml` |
| `opencode` | `configs/experiments/macro_runs/imo_answerbench_opencode_qwen35_27b.yaml` |
| `openclaw` | `configs/experiments/macro_runs/imo_answerbench_openclaw_qwen35_27b.yaml` |
| `zeroclaw` | `configs/experiments/macro_runs/imo_answerbench_zeroclaw_qwen35_27b.yaml` |

## Smoke and full runs

The macro configs select the full `train` split.

1. Smoke first: add `-o benchmark.config.max_tasks=1 -o num_samples=1` and use a
   fresh `run_id`.
2. Review the model, output, timeout, and concurrency settings.
3. Remove the `max_tasks` override for the full run. Keep `scorer.name: imo_verify`.

## Scorer: `imo_verify`

- Config validation rejects `benchmark.name: imo_answerbench` with any scorer other
  than `imo_verify`. Runs scored with `math_verify` are non-canonical audit
  artifacts, not support evidence.
- `imo_verify` is a repo-local heuristic scorer, not an external official verifier.
- It is intentionally conservative: it blocks symbolic-to-numeric false positives,
  but can over-split some comma-heavy answer forms, so false negatives remain
  possible.

## DirectLLM

DirectLLM calls the OpenAI-compatible endpoint directly and scores the returned
answer with `imo_verify`. It captures logprobs by default.

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/imo_answerbench_directllm_qwen35_27b.yaml \
  -o run_id=imo_directllm_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

Full split on a local vLLM Qwen endpoint with greedy (`temperature=0.0`) decoding:

```bash
source scripts/activate.sh
export PYTHONPATH=$PWD
export HF_ENDPOINT=https://hf-mirror.com
export HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export QWEN_VLLM_API_BASE=http://127.0.0.1:8011/v1
export QWEN_VLLM_API_KEY=EMPTY

python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/imo_answerbench_directllm_qwen35_27b.yaml \
  -o run_id=imo_answerbench_direct_llm_qwen35_27b_localvllm \
  -o output_dir=./results/imo_answerbench_direct_llm_qwen35_27b_localvllm \
  -o max_concurrent=20 \
  -o agent.config.model='Qwen/Qwen3.5-27B' \
  -o agent.config.api_base="$QWEN_VLLM_API_BASE" \
  -o agent.config.api_key="$QWEN_VLLM_API_KEY" \
  -o agent.config.temperature=0.0 \
  -o agent.config.top_p=0.95 \
  -o agent.config.max_tokens=32768 \
  -o agent.config.stream=true
```

For short OpenRouter canaries on `Qwen/Qwen3.5-27B`, set
`agent.config.extra_body.reasoning.enabled=false` to get terse outputs. The
provider otherwise emits hidden reasoning tokens even for tiny prompts, which can
dominate latency without changing the visible boxed answer. This is a
canary-only override; benchmark defaults keep reasoning enabled.

## OpenCode

OpenCode runs the `opencode` CLI. The Qwen macro config sets
`agent.config.system_prompt` directly and installs no extra OpenCode agent file.

Build the controller image once:

```bash
docker build --network host \
  -f alphadiana/harness/opencode/deploy/Dockerfile.controller \
  -t alphadiana/tb2-opencode-controller:latest .
```

Smoke:

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/imo_answerbench_opencode_qwen35_27b.yaml \
  -o run_id=imo_opencode_smoke -o benchmark.config.max_tasks=1 -o num_samples=1
```

- The configs use Docker controller isolation (`controller_mode: docker`). For
  debugging only, override `-o agent.config.controller_mode=host`.
- The macro config uses `timeout: 1800`; shorter bounds can kill valid slow model
  output before it reaches scoring.
- To capture logprobs against a local vLLM endpoint, add these overrides to the
  smoke command:

  ```bash
    -o agent.config.model=custom/Qwen/Qwen3.5-27B \
    -o agent.config.model_name=Qwen/Qwen3.5-27B \
    -o agent.config.api_base=http://127.0.0.1:8011/v1 \
    -o agent.config.api_key=EMPTY \
    -o agent.config.controller_network=host \
    -o agent.config.capture_logprobs=true \
    -o agent.config.top_logprobs=20
  ```

  A captured task record carries `metadata.logprobs_capture_status="captured"` and
  `token_entropy_stats`. Use an unused `run_id`; `--redo-all` is not a recovery
  mechanism.

The full Docker setup and reproduction guidance is in the
[OpenCode harness guide](../harnesses/opencode.md).

## OpenClaw

OpenClaw uses ROCK auto-deploy and the gateway config in
`alphadiana/harness/openclaw/deploy/`. ROCK services must be healthy before the
run; `scripts/activate.sh` loads the local ROCK port configuration.

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/imo_answerbench_openclaw_qwen35_27b.yaml \
  -o run_id=imo_openclaw_smoke -o benchmark.config.max_tasks=1
```

- Each task runs in a fresh ROCK sandbox session. Runs that reused one session
  across tasks are not comparable evidence.
- Benchmark runs skip the OpenClaw chat-completions warmup, which could otherwise
  leave a `READY`/bootstrap response in the first task.
- When the model returns only partial reasoning, the record keeps
  `predicted=null` with `metadata.partial_reasoning_only=true` and the preserved
  trace; it is scored as a normal sample.

## ZeroClaw

ZeroClaw uses the same ROCK auto-deploy path as AIME. Unlike the AIME quickstart
in the root `README.md`, a benchmark smoke counts only when the task executes
inside a ROCK sandbox, so do not clear `agent.config.rock_image`.

Start ROCK first. If another worktree is already using ROCK, edit
`scripts/.rock_ports.env` before startup so this worktree gets isolated
admin/proxy/redis/ray ports.

```bash
bash install/setup/start_zeroclaw.sh
source scripts/rock_env.sh

python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/imo_answerbench_zeroclaw_qwen35_27b.yaml \
  -o run_id=imo_zeroclaw_smoke -o benchmark.config.max_tasks=1
```

- Streaming stays on, and AlphaDiana writes ZeroClaw `provider_timeout_secs`
  equal to `request_timeout` unless you override it. Without it, the CLI falls
  back to its internal 120 s provider timeout and aborts long streamed math
  responses.
- An empty provider response fails the task with `score_status=runtime_error` and
  `metadata.failure_reason=empty_response`; the failure record is preserved.
