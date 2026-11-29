# SWE-bench Verified

SWE-bench Verified (`benchmark.name: swe_bench`, dataset
`SWE-bench/SWE-bench_Verified`) runs an agentic harness **inside an official
per-task SWE container**. For each task:

1. the `swebench_container` sandbox starts the official instance image;
2. the agent edits the repository and emits a patch;
3. the `swe_bench` scorer hands that patch to the official `swebench` evaluator
   (`report.json`, `run_instance.log`, and `test_output.txt` are attached as
   artifacts).

There is no `direct_llm` path; the task needs an agent acting inside a
container. For the smaller reproduction set see
[SWE-bench Verified Mini](./swebench-verified-mini.md).

## Prerequisites

```bash
source .venv/bin/activate         # or scripts/activate.sh for a ROCK installation
docker ps                         # the swebench_container sandbox needs Docker
```

Point the harness at an OpenAI-compatible endpoint:

```bash
export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

How the task container reaches a host-loopback provider:

- **OpenClaw and ZeroClaw** (runtime-managed) bridge it through a host-side proxy
  and advertise a container-reachable address automatically: Docker Desktop uses
  `host.docker.internal`; Linux uses the detected Docker bridge gateway. For a
  custom container runtime, set `ALPHADIANA_CONTAINER_HOST` to a host address
  reachable from its containers.
- **OpenCode** connects to the provider directly from the task container. Use a
  container-reachable hosted endpoint or, on Linux, set
  `sandbox.config.network_mode=host` for a host-loopback model.
- Do not hard-code a bridge IP in a checked-in config.

If the dataset is slow to fetch from Hugging Face, see the
[anonymous mirror setup](../getting-started/troubleshooting.md#dataset-fails-to-download).
Install the SWE extras once with
`pip install -e '.[agents,benchmarks,swebench]'`.

## Supported modes

All three agentic harnesses run through `runtime: swebench_container` plus
`sandbox.name: swebench_container`. Each ships as a checked-in smoke config;
scale a full run by raising `benchmark.config.max_tasks`.

| Harness | How the agent runs in the task container | Smoke config |
| --- | --- | --- |
| `openclaw` | starts an `openclaw` gateway in the container; AlphaDiana drives it over the OpenAI-compatible API | `configs/experiments/macro_runs/swe_bench_verified_openclaw_qwen35_27b.yaml` |
| `opencode` | runs `opencode run` directly; the patch is taken from `git diff HEAD` | `configs/experiments/macro_runs/swe_bench_verified_opencode_qwen35_27b.yaml` |
| `zeroclaw` | runs the `zeroclaw` CLI in the container | `configs/experiments/macro_runs/swe_bench_verified_zeroclaw_qwen35_27b.yaml` |

- `validate` only checks the config shape. `run` pulls the dataset, starts the
  per-task container, runs the agent, and invokes the official evaluator, so it
  needs Docker and a reachable model.
- Provider context overflows and transport errors are preserved as explicit
  failure records rather than empty patches. They indicate an unsuccessful model
  attempt, not a harness-level passing run.
- A `dashboard X` means the pipeline ran but the patch did not solve the task (a
  model result, not an execution failure).

## Shared config

The three configs share the benchmark, sandbox, and scorer blocks:

```yaml
benchmark:
  name: swe_bench
  config:
    dataset: SWE-bench/SWE-bench_Verified
    split: test
    include_hints: false        # do not append hints_text to the problem
    max_tasks: 1                # smoke; raise for a full run
sandbox:
  name: swebench_container      # one official instance container per task
  config:
    namespace: swebench
    keep_container: false       # remove the container after each task
    keep_logs: true
    gateway_port: 8080          # mapped port for the OpenClaw gateway
scorer:
  name: swe_bench               # official swebench harness applies + tests the patch
  config:
    timeout: 1800
```

## OpenClaw

`configs/experiments/macro_runs/swe_bench_verified_openclaw_qwen35_27b.yaml` sets `runtime: swebench_container` and
`openclaw_config_path: alphadiana/harness/openclaw/deploy/openclaw_swe_bench.runtime.json`.
At run time the harness installs and starts an `openclaw` gateway inside each
task container, injects the three `OPENAI_*` variables into the runtime JSON, and
talks to the gateway over `/v1/chat/completions`. Artifacts include the OpenClaw
session trajectory and gateway logs.

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/swe_bench_verified_openclaw_qwen35_27b.yaml \
  -o run_id=swebench-openclaw-smoke -o benchmark.config.max_tasks=1
```

## OpenCode

`configs/experiments/macro_runs/swe_bench_verified_opencode_qwen35_27b.yaml` runs `opencode run` directly in the
container (no gateway) and extracts the final patch with `git diff HEAD`. It
reads the model endpoint from the three `OPENAI_*` variables and writes the
provider config to `opencode.json` inside the container. For a Linux-local
provider bound to `127.0.0.1`, add `-o sandbox.config.network_mode=host`.

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/swe_bench_verified_opencode_qwen35_27b.yaml \
  -o run_id=swebench-opencode-smoke -o benchmark.config.max_tasks=1
```

## ZeroClaw

`configs/experiments/macro_runs/swe_bench_verified_zeroclaw_qwen35_27b.yaml` runs the `zeroclaw` CLI in the task
container; artifacts include `zeroclaw_output.txt` and `zeroclaw_stderr.log`.

```bash
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/swe_bench_verified_zeroclaw_qwen35_27b.yaml \
  -o run_id=swebench-zeroclaw-smoke -o benchmark.config.max_tasks=1
```

## Gotcha: container networking

If a task container is up and the gateway log looks healthy but the host side of
`/v1/models` resets, check the rendered `openclaw.json` `gateway.bind` /
`customBindHost` before suspecting the model:

- The gateway must not bind only to `127.0.0.1`.
- A bridge-network container cannot use the host's loopback address directly;
  use the runtime-managed bridge described above or explicit host networking for
  direct container-to-provider traffic.

OpenClaw is installed in-container via `npm`, backed by a host-side
`libsignal-node` git mirror so the install does not need to reach GitHub.

## Result locations

Per-task results land under `results/<run_id>/`:

- `tasks/<task_id>.json` is a JSON list of sample records, even when
  `num_samples=1` (a non-`-` `dashboard` letter in the selected row means the
  pipeline ran).
- `logs/swebench_container/` and `swe_bench_logs/` hold build and evaluation logs.
- the official evaluator output (`report.json`, `run_instance.log`,
  `test_output.txt`) is attached as task artifacts.

Scoring:

- Empty patches and patches explicitly rejected by the official harness score
  zero.
- An interrupted evaluation or an official report with no test verdict leaves
  `score` and `correct` null; the record keeps the evaluator marker under
  `score_metadata.status_marker` when one is available.
- Check `score_status` and measurement coverage before comparing solve rates.

A smoke run is healthy when `results/<run_id>/tasks/<task_id>.json` exists and
the relevant sample row (`data[0]` for a single-sample run) has no `error` and a
`dashboard` letter of `O` or `X` (not `-`).
