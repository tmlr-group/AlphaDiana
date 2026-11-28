# Single-Task Rollout

`alphacore_cli.evaluation.single_rollout` runs exactly one task with one agent and prints a
compact JSON result. It is meant for external controllers such as AlphaHebe that
schedule individual rollouts themselves. It wraps the normal `Runner`, so
harnesses, benchmarks, scorers, and result files behave exactly as in
`alphadiana run`.

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_hle_verified.yaml \
  --output result.json
```

## Options

| Option | Meaning |
|---|---|
| `CONFIG` | A normal AlphaDiana YAML config. It must load exactly one task unless `--task-id` is given. |
| `--task-id ID` | Select one task when the config loads several. |
| `--import MODULE` | Import a plugin module before setup so it can register benchmarks, scorers, or harnesses. May be repeated. |
| `--run-id ID` | Use this run ID. By default the config `run_id` gets a random suffix. |
| `-o/--override key=value` | Same override syntax as `alphadiana run`. |
| `--output PATH` | Also write the JSON result to a file. |

## Behavior

- Every call executes the task in a fresh run directory. `redo_all` is forced,
  and an explicit `--run-id` that already has results is rejected rather than
  resumed, so a repeated call never returns an earlier record.
- `num_samples` must be `1`.
- The process exits with `0` whenever the Runner produced a record, including
  error records such as `runtime_error`; inspect `status`. It exits with `1` and
  prints `{"status": "error", ...}` when the config, plugin import, task
  selection, or setup fails.

## Result

```json
{
  "status": "complete",
  "score_status": "valid_scored",
  "outcome_category": "candidate_score",
  "run_id": "pi-hle-verified-3f2a9c1b7d4e",
  "task_id": "hle_verified_...",
  "agent": {"name": "pi", "version": "model-deployment-v1"},
  "benchmark": "hle_verified",
  "scorer": "hle_verified",
  "predicted": "D",
  "correct": true,
  "score": 1.0,
  "rationale": "",
  "cost": {"wall_seconds": 812.4, "tokens": {"prompt_tokens": 4604, "completion_tokens": 9120}},
  "evidence": {
    "result_jsonl": "/abs/results/single_rollout/<run_id>.jsonl",
    "task_record": "/abs/results/single_rollout/<run_id>/tasks/<task_id>.json",
    "run_manifest": "/abs/results/single_rollout/<run_id>/run_manifest.json",
    "artifact_manifest": {},
    "trajectory_available": true
  }
}
```

`status` is `complete` only for `valid_scored` records; otherwise it repeats the
record's canonical `score_status`. `outcome_category` distinguishes a measured
`candidate_score` from `candidate_failure`, `serving_failure`,
`infrastructure_failure`, and `evaluation_failure`. Ambiguous runtime or agent
errors use `execution_failure` until their origin is known. Remaining invalid
statuses (`unscored`, `preserved_failure`, or an unrecognized status) use
`unscored_failure`; this is not a candidate reward. For any invalid status,
top-level `score` and `correct` are `null` even if a scorer wrote a numeric
fallback; the raw record and its diagnostic fields remain under `evidence`.
Consumers must require `score_status: valid_scored` before using a value as a
training reward. A bad candidate, including an ALE compilation failure returned
by the official judge, can still be a valid measured low score. ALE
`INTERNAL_ERROR` and scorer/evaluator exceptions are not.

## Harness x benchmark templates

AlphaDiana registers the benchmark and scorer keys `hle_verified`,
`ale_bench`, and `evox_problems` during setup. For the separate prepared
`evox_native` route, use the [prepared SkyDiscover catalog guide](../benchmarks/evox-native.md).

`configs/examples/single_rollout/` has one entry per combination:

| Harness | HLE-Verified | ALE-Bench | EvoX problems |
|---|---|---|---|
| Pi | `pi_hle_verified.yaml` | `pi_ale_bench.yaml` | `pi_evox_problems.yaml` |
| DeepSeek harness | `deepseek_hle_verified.yaml` | `deepseek_ale_bench.yaml` | `deepseek_evox_problems.yaml` |

For Pi, run each template as a separate rollout (set the prerequisites below
first). These commands are examples, not claims of a live end-to-end run:

```bash
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_hle_verified.yaml \
  --output hle-result.json
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_ale_bench.yaml \
  --output ale-result.json
python -m alphacore_cli.evaluation.single_rollout configs/examples/single_rollout/pi_evox_problems.yaml \
  --output evox-result.json
```

The templates read these environment variables:

| Variable | Used for |
|---|---|
| `PI_HARNESS_IMAGE`, `DEEPSEEK_HARNESS_IMAGE` | Native harness image IDs (`sha256:<64 hex>`) |
| `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` | Model endpoint |
| `SKYDISCOVER_PATH` | Clean SkyDiscover checkout at the pinned revision (EvoX only) |

## Prerequisites

- Install the AlphaDiana CLI profile and the AlphaDiana `ale-bench` or
  `evox-problems` extra when selecting that benchmark.
  [Installation](installation.md#install-the-package)
- Rootless Podman and built native harness images; see
  [Native Podman harnesses](../harnesses/native-podman.md). A local model service
  is reachable from the container at `host.containers.internal`.
- A model endpoint that accepts tool calls. Pi and the DeepSeek harness send
  tools with `tool_choice: auto`; a vLLM server must be started with
  `--enable-auto-tool-choice` and a matching `--tool-call-parser`, or every
  request fails with HTTP 400 and the record is a `runtime_error`.
- HLE-Verified: use the [public HLE-Verified snapshot](https://huggingface.co/datasets/skylenage-ai/HLE-Verified/tree/0bc83643672d4f68a5f89998617a639d85e7318b).
  For offline use, point `benchmark.config.dataset` at a complete local dataset
  directory. The run records the local source and the dataset loader's fingerprint
  when available. For results tied to the Hub revision, use the Hub dataset ID
  with the pinned revision.
- ALE-Bench: Docker and the official judge image.
- EvoX problems: a clean SkyDiscover checkout at the revision in the template.

Set the `agent.config.timeout` in each template to the per-task budget. Native
Pi timeouts after container creation are completed scored-zero attempts;
container setup/cleanup failures and provider errors are invalid. The native
agent force-removes its task container in `finally`, and `single_rollout`
tears down the runner in `finally`. A hard kill (`SIGKILL`/machine loss) cannot
run these handlers; the outer worker must clean containers with the
`alphadiana.execution` label before retrying. Do not interpret process exit
code `0` alone as a valid score.

For cancellation, persist a fresh 32-hex execution ID **before** launching and
pass it as `--override agent.config._execution_id=<id>`. This is the container
ownership label, not the Runner's separate task execution ID. After stopping
the worker (and its process group), the supervisor can call:

```bash
python -c 'import sys; from alphadiana.harness.native import cleanup_podman_execution; cleanup_podman_execution(sys.argv[1])' "$execution_id"
```

Retrying this cleanup is safe. Never clean another live execution's label or
run global container pruning. `KeyboardInterrupt` propagates through the
native solve's cleanup; `SIGTERM` has no graceful handler in this CLI, and
`SIGKILL` cannot run `finally`, so both require the supervisor's cleanup.
The opt-in test below creates two lightweight real Podman containers and
verifies that orphan cleanup removes only its execution, including on retry:

```bash
read -r -p 'Local Podman image with sleep: ' local_image
image_id=$(podman image inspect --format '{{.Id}}' "$local_image") &&
  ALPHADIANA_LIFECYCLE_IMAGE="$image_id" \
  python -m pytest tests/unit/harness/environments/test_native_cleanup_runtime.py -q
```

This tests the real cleanup primitive, not a killed Pi process or a live model.

## Known limitations

- The DeepSeek harness requests `reasoning_effort: high`. Endpoints that accept
  only other effort values, such as Qwen3.8 chat templates, reject the request.
- The native harness timeout covers queueing at the model endpoint. On a busy
  endpoint a long reasoning request can time out before any answer is produced.

## Evaluator coverage snapshot for issue #14 (2026-09-17)

The following checks are narrower than a Pi/Qwen end-to-end benchmark run:

| Family | Checked on pinned dependencies | Not yet established |
|---|---|---|
| ALE-Bench | Source commit `f7d927906dc1dcd860ee086e4560d576438b1354`; fresh A800 official `ahc027` public judge replay: 5 seeds, `ACCEPTED`, absolute score `49649610`, reward `1.0070571544210363e-07`. | This replays a stored DFS candidate, not fresh Pi/Qwen generation. No private seeds were evaluated. |
| EvoX | SkyDiscover commit `700711ec4c37d0be677456f66d38461310c0bcf8`: original Python `circle_packing/evaluator.py` seed **0.3642368945** (gpu-host-2); default `third_autocorr_ineq/evaluator` Docker seed **0.5783624315** (A800). The corrected smoke expects deliberately failing sources to retain the official candidate verdict: finite zero, `correct=False`, `valid_scored`. | Only these selected evaluator paths were checked. Both the Python backend and the autocorrelation shell ignore `mode`; neither provides an independent held-out split. Resolver, Harbor, GPU, and multi-file problems are outside this adapter's scope. |
| HLE-Verified | The Pi template and plugin are present; this change tests the result contract. | No new live HLE/Pi run was made for this change. Keep final-audit item-level evidence out of optimization. |

## Replay evaluator checks with Diana

For the EvoX seed smoke, install Diana and use a clean SkyDiscover checkout at
the commit above:

```bash
python scripts/validation/validate_skydiscover_evaluator.py /path/to/skydiscover
python scripts/validation/validate_skydiscover_evaluator.py /path/to/skydiscover --invalid-source
```

These commands use Diana's adapter. They invoke the original SkyDiscover
evaluator on trusted seed code and a deliberately
failing source, respectively; the latter must retain the evaluator's measured
candidate-failure zero and error message. Machinery failures still raise typed
verifier errors, with no reward. They do not exercise the Pi model. To select the default
container evaluator instead, add `--problem third_autocorr_ineq`. That
evaluator ignores `mode`, as does the Python backend used for `circle_packing`;
neither `train`/`test` pair is an independent held-out split.

To replay the accepted ALE candidate using the pinned installed ALE checkout,
cached published data (`ahc027.zip` and `problem_ids_lite.txt`), and Docker:

```bash
python scripts/validation/validate_ale_evaluator.py /path/to/ALE-Bench /path/to/data \
  scripts/validation/fixtures/ahc027_dfs.cpp
```

The script verifies the clean source commit and dataset digest and reports the
judge image ID, candidate digest, seed-set digest, and official score. The DFS
fixture is derived from the earlier model-generated DFS candidate and is not
a model-quality baseline.
