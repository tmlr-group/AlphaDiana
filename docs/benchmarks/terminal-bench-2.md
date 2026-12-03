# terminal-bench-2

This runbook covers local AlphaDiana evaluation and smoke validation of
`terminal-bench-2` (TB2). It is not a claim of strict Harbor-equivalent
leaderboard execution.

## Choose a route

| Route | Use for | Owner of task container and verifier |
|---|---|---|
| `opencode`, `openclaw`, `zeroclaw` macro configs (this page) | Local AlphaDiana evaluation and smoke validation | AlphaDiana `terminal_bench2` loader and scorer |
| [`terminal_bench2_pi_harbor`](../harnesses/pi-harbor.md) | Harbor-backed Pi integration | Harbor; the completed trial is imported for reporting and optional post-run metrics |
| [`terminus2_native`](#native-terminus2-through-runner-and-the-python-api) | Harbor-free Terminus JSON loop on Diana's TB2 sandbox | AlphaDiana owns the persistent shell, original verifier and trajectory |
| `terminus2` | Historical Harbor-backed Terminus2 route | Harbor; Diana keeps native evidence and scores the observed reward |
| [Official leaderboard path](#official-leaderboard-path-harbor--terminus-2) | The benchmark-plan `direct_llm` baseline | Standalone Harbor CLI with the upstream `terminus-2` agent and output schema |

| Mode | Checked-in smoke config |
|---|---|
| `opencode` | `configs/experiments/macro_runs/terminal_bench2_opencode_qwen35_27b.yaml` |
| `openclaw` | `configs/experiments/macro_runs/terminal_bench2_openclaw_qwen35_27b.yaml` |
| `zeroclaw` | `configs/experiments/macro_runs/terminal_bench2_zeroclaw_qwen35_27b.yaml` |

The three smoke configs share the AlphaDiana `terminal_bench2` loader and scorer,
read `TERMINAL_BENCH2_DIR`, and pin the same small task set (`db-wal-recovery`,
`overfull-hbox`, `adaptive-rejection-sampler`) for a reproducible first run.
To run a different task set, override `benchmark.config.task_ids` in a separately
named config. This checkout ships no TB2 full-run config.

## Prerequisites

Activate an environment with the
[AlphaDiana CLI and benchmarks extra](../getting-started/installation.md). Run
from the AlphaDiana checkout root on a Linux host with rootless Podman:

```bash
export OPENAI_BASE_URL="http://127.0.0.1:${QWEN_VLLM_PORT:-8011}/v1"
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

For OpenRouter, set `OPENAI_BASE_URL=https://openrouter.ai/api/v1` and
`OPENAI_MODEL_NAME=qwen/qwen3.5-27b`. The smoke configs read the model from
`${OPENAI_MODEL_NAME}`, so switching the environment is enough. Log output goes
to `ALPHADIANA_TB2_LOGS_DIR` (`agent.config.logs_base_dir`).

Then prepare, in order:

1. the [public task checkout](#prepare-tasks);
2. the [task images](#pre-pull-task-images);
3. the [runtime source image](#prepare-runtime-source-images) for your harness.

## Prepare tasks

Fetch the public TB2 task snapshot used by these examples. Each task is an
immediate child of the checkout root.

```bash
TERMINAL_BENCH2_SOURCE_ROOT=$(mktemp -d)
git -C "$TERMINAL_BENCH2_SOURCE_ROOT" init
git -C "$TERMINAL_BENCH2_SOURCE_ROOT" fetch --depth=1 \
  https://github.com/harbor-framework/terminal-bench-2.git \
  2fd12b88aafdd04a52c298e3940bcb189f9766d6
git -C "$TERMINAL_BENCH2_SOURCE_ROOT" checkout --detach FETCH_HEAD
export TERMINAL_BENCH2_DIR="$TERMINAL_BENCH2_SOURCE_ROOT"
```

To run only a staged subset, point the same variable at that subset:

```bash
smoke_root=$(mktemp -d)
cp -a "$TERMINAL_BENCH2_SOURCE_ROOT/db-wal-recovery" "$smoke_root/"
export TERMINAL_BENCH2_DIR="$smoke_root"
```

`TERMINAL_BENCH2_DIR` must be a directory whose immediate children are task
directories. The loader skips non-task directories such as `.git` and `jobs`.

## Pre-pull task images

Before any smoke or full run:

```bash
python - <<'PY'
import os
import subprocess
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib  # Included in the benchmarks extra on Python 3.10.

images = set()
for task_toml in Path(os.environ["TERMINAL_BENCH2_DIR"]).glob("*/task.toml"):
    with task_toml.open("rb") as f:
        data = tomllib.load(f)
    image = data.get("environment", {}).get("docker_image")
    if image:
        images.add(image)
for image in sorted(images):
    registry = image.split("/", 1)[0]
    if "." not in registry and ":" not in registry and registry != "localhost":
        image = f"docker.io/{image}"
    subprocess.run(["podman", "pull", image], check=True)
PY
```

For the default smoke task only:

```bash
podman pull docker.io/alexgshaw/db-wal-recovery:20251031
```

## Prepare runtime source images

The native agents run inside a derived task image, so each needs a runtime source
image (not a controller container). Build the one for your harness from the
checkout root:

```bash
# OpenClaw
export TB2_OPENCLAW_RUNTIME_IMAGE=localhost/alphadiana-openclaw-swebench-runtime-source:latest
podman build -f alphadiana/harness/openclaw/deploy/Dockerfile \
  -t "$TB2_OPENCLAW_RUNTIME_IMAGE" alphadiana/harness/openclaw/deploy

# OpenCode
export TB2_OPENCODE_RUNTIME_IMAGE=localhost/alphadiana/tb2-opencode-controller:latest
podman build -f alphadiana/harness/opencode/deploy/Containerfile.podman-controller \
  -t "$TB2_OPENCODE_RUNTIME_IMAGE" alphadiana/harness/opencode/deploy

# ZeroClaw
export TB2_ZEROCLAW_RUNTIME_IMAGE=localhost/zeroclaw-reasoning:0.6.9
podman build -f alphadiana/harness/zeroclaw/deploy/Dockerfile \
  -t "$TB2_ZEROCLAW_RUNTIME_IMAGE" alphadiana/harness/zeroclaw/deploy
```

The first native-agent run builds a derived
`alphadiana-tb2-runtime:<agent>-<fingerprint>` image from the task image plus the
selected runtime source image.

For ZeroClaw, put large temporary files on a data disk:

```bash
export TMPDIR="${ALPHADIANA_TMPDIR:?set ALPHADIANA_TMPDIR to a writable data-volume path}"
mkdir -p "$TMPDIR"
```

## Runtime model

| Mode | Contract | What the model sees |
|---|---|---|
| `direct_llm` | Helper-workspace controller | `tb2-exec`, `tb2-copy-from`, `tb2-copy-to`, `tb2-test` |
| `opencode`, `openclaw`, `zeroclaw` | Native in-container: AlphaDiana derives a runtime image from the task image, starts that task container directly, and runs the agent CLI inside it | The live task filesystem; `tb2-exec` / `tb2-copy-*` are not exposed |

For the native agents, `/tests/test.sh` and `reward.txt` stay unchanged and the
outer harness runs verification once at the end. TB2 does not use ROCK.

Harness-specific behaviour:

- **OpenClaw** fails fast when the provider context window is below
  `agent.config.min_context_window` (default 32768); set
  `fail_on_small_context_window: false` to only record the preflight. Treat it as
  experimental on OpenRouter/Qwen.
- **ZeroClaw** defaults `security_sandbox_enabled` to `false` on TB2, so ZeroClaw
  does not start its own internal Docker sandbox, which would hide the task
  workspace.

## Smoke runs

Validate, then run the smoke configs:

```bash
for agent in opencode openclaw zeroclaw; do
  python -m alphacore_cli.evaluation.commands validate \
    configs/experiments/macro_runs/terminal_bench2_${agent}_qwen35_27b.yaml
done

python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/terminal_bench2_opencode_qwen35_27b.yaml --redo-all
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/terminal_bench2_openclaw_qwen35_27b.yaml --redo-all
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/terminal_bench2_zeroclaw_qwen35_27b.yaml --redo-all
```

Useful overrides for a bounded run: `-o benchmark.config.tasks_dir=...`,
`-o benchmark.config.max_tasks=3`, `-o agent.config.model_name=...`, and for
OpenCode `-o agent.config.model=custom/<model> -o agent.config.streaming=true`.

A smoke succeeds when the task loads, the selected agent path runs,
`/tests/test.sh` runs, and a scored JSONL result is written, even if the verifier
reward is `0`. It does not mean the agent is competitive across the full
benchmark. The first task can take minutes before its JSON appears (container
bring-up plus verifier startup); that gap alone does not mean the run stalled.

### ZeroClaw single-task smoke

Stage `db-wal-recovery` ([Prepare tasks](#prepare-tasks)) and build the ZeroClaw
source image ([Prepare runtime source images](#prepare-runtime-source-images)):

```bash
export OPENAI_BASE_URL=https://openrouter.ai/api/v1/
export OPENAI_API_KEY="${OPENAI_API_KEY:?set the OpenRouter API key}"
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
test -f "${TERMINAL_BENCH2_DIR:?stage db-wal-recovery first}/db-wal-recovery/task.toml"
podman image inspect "${TB2_ZEROCLAW_RUNTIME_IMAGE:?build the ZeroClaw image first}" >/dev/null
export TMPDIR="${ALPHADIANA_TMPDIR:?set ALPHADIANA_TMPDIR to a writable data-volume path}"
mkdir -p "$TMPDIR"
podman pull docker.io/alexgshaw/db-wal-recovery:20251031

python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/terminal_bench2_zeroclaw_qwen35_27b.yaml \
  -o run_id=smoke_tb2_zeroclaw_dbwal
```

The assistant trajectory contains normal task reasoning with runtime logs
sanitized out, and does not expose `tb2-exec` / `tb2-copy-*`.

## Podman task-container readiness

`scripts/validation/run_podman_terminal_bench2_readiness.sh` validates the
smoke configs end to end. Prepare tasks and runtime source images first.

- It discovers all three macro configs by default: build all three runtime
  images, or point `PODMAN_TB2_CONFIG_DIR` at a directory containing only the
  configs you want to validate.
- The provider probe uses the OpenCode runtime image by default. Without that
  image, set `PODMAN_TB2_PREFLIGHT_PROVIDER_IMAGE` to an available image with
  Node.js.
- Set the endpoint URL, API key and served model name.

```bash
export TERMINAL_BENCH2_DIR="${TERMINAL_BENCH2_DIR:?prepare the task root first}"
export OPENAI_BASE_URL="${OPENAI_BASE_URL:-http://127.0.0.1:8011/v1}"
export OPENAI_API_KEY="${OPENAI_API_KEY:?set the endpoint credential}"
export OPENAI_MODEL_NAME="${OPENAI_MODEL_NAME:-qwen3.5-27b}"
export ALPHADIANA_TB2_LOGS_DIR="$PWD/logs/podman-terminal-bench2-readiness/task-logs"
export PODMAN_TB2_RUN_PREFIX=podman_tb2_$(date +%Y%m%d_%H%M%S)

bash scripts/validation/run_podman_terminal_bench2_readiness.sh validate
bash scripts/validation/run_podman_terminal_bench2_readiness.sh preflight
bash scripts/validation/run_podman_terminal_bench2_readiness.sh pilot
bash scripts/validation/run_podman_terminal_bench2_readiness.sh audit
```

The audit must retain every planned task and its runtime/verifier evidence. A
correct or incorrect answer can be `valid_scored`; missing infrastructure or
verifier evidence cannot count as a successful pilot. Record the actual image,
provider and candidate identities for each new run.

## Full runs

The macro configs are bounded smoke entry points. For a full evaluation, create
and review a dedicated config that points `benchmark.config.tasks_dir` at the
complete task checkout and sets the intended task selection, runtime, timeouts,
output directory, and concurrency.

| Mode | Recommended `max_concurrent` |
|---|---|
| `direct_llm` | 4 |
| `opencode` | 2 |
| `openclaw` | 1 |
| `zeroclaw` | 1 |

Raise these only if the machine has enough container and API capacity.

## Result interpretation

A verifier-scored `terminal_bench2` result requires an observed reward and
successful verifier evidence (`verifier_status: ok`, or `skipped_duplicate` with an
observed reward). Within that valid population:

- an observed `reward.txt == "1"` means pass;
- an observed non-`1` reward means fail.

Outside it:

- A missing or unreadable reward is not pass/fail evidence. For example, a
  `skipped_duplicate` verifier with no observed reward file records
  `metadata.reward=null`, `metadata.verifier_reward_observed=false` and
  `score_status=verifier_error`; a missing reward records
  `metadata.verifier_status=missing_reward`.
- Verifier failures use `verifier_error`; separately classified provider/runtime
  failures keep their own statuses. They stay outside valid-scored coverage
  rather than becoming measured model failures.

Timeout normalization follows the
[shared status rules](../architecture/scoring-and-results.md). Inspect the JSONL
`score_status` before interpreting a score.

## Native Terminus2 through Runner and the Python API

Select `agent.name: terminus2_native` for the study path. Runner creates the
original TB2 task container, starts one persistent shell, executes bounded
Terminus JSON command batches, requires two consecutive completion requests, and
runs the task's original verifier. This route does not import Harbor.

Select `agent.name: terminus2` only for the historical Harbor-backed executor in
`alphadiana/harness/terminus2/agent.py`.

The three-task, one-sample
[native acceptance config](../../configs/acceptance/api/terminal_bench2_terminus2_native.yaml)
requires official task assets, Podman, and model-provider settings. It applies a
40-assistant-turn and 60-command study cap and retains the original verifier
snapshot. The older
[Harbor acceptance config](../../configs/acceptance/api/terminal_bench2_terminus2.yaml)
remains separate.

- [Runtime inputs](../../configs/acceptance/api/README.md#runtime-inputs)
- [Saved-run rescoring](../getting-started/python-api.md#reopen-and-rescore)
- [Harbor verifier replay guide](../harnesses/harbor-verifier-replay.md): the
  snapshot boundary and model-free fixture checks

This Runner path is separate from the standalone `harbor run` reproduction below;
each route keeps its own config and output schema.

## Official leaderboard path (Harbor + Terminus-2)

The benchmark-plan `DirectLLM x terminal-bench-2` baseline uses the official
`terminal-bench-2` repository and Harbor's built-in `terminus-2` agent. It runs
outside the AlphaDiana runtime: Harbor owns the system prompt, execution and
output schema, and the AlphaDiana task-container harness
(`alphadiana/harness/direct_llm/terminal.py`) is not on this path.

Minimal invocation from the upstream repository:

```bash
cd /path/to/terminal-bench-2
unset ALL_PROXY all_proxy HTTP_PROXY HTTPS_PROXY http_proxy https_proxy
export OPENROUTER_API_KEY=...

uv run harbor run --path . \
  --agent terminus-2 \
  --model openrouter/qwen/qwen3.5-27b \
  --n-concurrent 3
```

For a local vLLM endpoint (Qwen3.5-27B; the serve-side flags match the official
spec):

```bash
python -m vllm.entrypoints.openai.api_server \
  --model Qwen/Qwen3.5-27B --host 0.0.0.0 --port "${QWEN_VLLM_PORT:-8011}" \
  --trust-remote-code --enable-auto-tool-choice --tool-call-parser qwen3_coder \
  --tensor-parallel-size 2 --gpu-memory-utilization 0.9 \
  --max-model-len 262144 --generation-config vllm \
  --override-generation-config '{"presence_penalty": 1.5}' \
  --served-model-name qwen3.5-27b Qwen/Qwen3.5-27B
```

- `--enable-auto-tool-choice --tool-call-parser qwen3_coder` is required for
  `terminus-2` to issue tool calls.
- `--generation-config vllm` ignores the model's shipped sampling defaults.
- Omitting `--reasoning-parser` keeps thinking tokens in `message.content`.

Install Harbor:

```bash
export DIRECTLLM_TB2_ROOT=/path/to/terminal-bench-2
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install harbor          # installs the `harbor` binary
```

No official TB2 campaign manifest is checked in. Use Harbor directly, or add and
review a campaign manifest before invoking `alphacore_cli.evaluation.campaign`.
The intended campaign command runs `harbor run --dataset terminal-bench@2.0 --agent
terminus-2 --model openai/qwen3.5-27b ...` at `temperature=0.0`,
`reasoning_effort=high`, `top_p=0.95`, `max_tokens=131072`, `--n-concurrent 10`
(pass@1); outputs land in `$DIRECTLLM_TB2_ROOT/jobs/<run_id>/`. The renderer and
dispatch live in `alphadiana/workflows/rollout_campaign.py`
(`_render_official_tb2_command`, `render_run_command`). Harbor upstream is
[github.com/laude-institute/harbor](https://github.com/laude-institute/harbor).
