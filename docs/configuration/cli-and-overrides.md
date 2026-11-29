# CLI & Overrides

The `alphadiana` command-line tool is a [Click](https://click.palletsprojects.com/) group
(`main` in `alphacore_cli/evaluation/commands.py`). Every workflow, from a single run to a
batch sweep, goes through one of its subcommands. This page covers:

- the [subcommands](#subcommands);
- the [`-o` dotted-override syntax](#the--o-override-syntax) and
  [`--redo-all`](#--redo-all);
- the [`run_id`](#run_id-conventions) and [`num_samples`](#num_samples-conventions)
  conventions, which govern where results land and how many samples each task produces;
- the [minimal config shape](#minimal-config-shape).

## Subcommands

| Command | Argument | Purpose |
|---------|----------|---------|
| `compute` | `<config.yaml>` | Run one evaluation experiment end to end. |
| `analyzer` | `<results.jsonl> ...` | Compute analysis JSON; add `--output-dir` to export figures. |
| `run` | `<config.yaml>` | Compatibility alias for `compute`. |
| `validate` | `<config.yaml>` | Load and validate a config without running. |
| `report` | `<results_dir>` | Regenerate a `RunSummary` from an existing results directory. |
| `batch` | `<config1.yaml> <config2.yaml> ...` | Run several configs sequentially (or with `--parallel`). |
| `env` | — | Check ROCK service health and ownership; print start instructions. |
| `list-benchmarks` | — | List the complete benchmark registry used by `Runner.setup()`. |
| `prepare-agent` | `<config.yaml> --cache-dir DIR` | Prepare reusable agent software without running a benchmark or model; see [OpenCode preparation](../harnesses/opencode.md#pin-and-prepare-agent-software). |
| `campaign-plan`, `campaign-run` | `<manifest>` | Plan and execute versioned campaigns; see [versioned campaigns](../workflows/versioned-campaigns.md). |

All commands that take a config accept `-o`/`--override` (see below). The `compute` and `batch`
commands additionally accept run-control flags.

### `compute`

```bash
alphadiana compute configs/experiments/macro_runs/aime2026_openclaw_qwen35_27b.yaml
```

`compute` runs these steps:

1. Builds the override dict and loads the config with `ExperimentConfig.from_yaml`.
2. Runs the `ConfigValidator`; hard errors abort with exit code 1, non-fatal warnings
   are printed.
3. Runs a Terminal-Bench-2 preflight, warns on inherited proxy env vars, and runs a
   ROCK service preflight for ROCK-backed runs.
4. Drives `Runner.setup() -> run() -> teardown()` in a `try`/`finally`.
5. Prints accuracy, mean score, Pass@k, Avg@k and completed/total counts. It exits 1
   when `strict_report` is set and the strict checks fail.

For an independent rerun, use a new run ID:

```bash
alphadiana compute configs/experiments/macro_runs/aime2026_openclaw_qwen35_27b.yaml \
  -o run_id=aime2026_openclaw_fresh
```

Choose an unused ID for each rerun. Existing tracked histories refuse in-place
`--redo-all`; see [checkpoint and recovery rules](#--redo-all).

### `validate`

```bash
alphadiana validate configs/experiments/macro_runs/aime2026_openclaw_qwen35_27b.yaml
```

Loads the config and runs the same `ConfigValidator` as `compute`, printing `Config is valid.`
when clean. Use this in CI or before launching a long sweep.

### `analyzer`

```bash
alphadiana analyzer results/run.jsonl
alphadiana analyzer results/run.jsonl --output-dir figures/run
alphadiana analyzer results/a.jsonl results/b.jsonl --output-dir figures/comparison --formats svg
alphadiana analyzer results/run.jsonl --judge --output-dir figures/annotated
```

This calls `ad.analyzer(artifacts, ...)` directly
([saved-run analysis](../analysis/saved-run-analysis.md)).

- Without `--output-dir` it prints `compute()` measurements as JSON.
- With `--output-dir` it calls `export()`, including source hashes, coverage and
  plotted data. Exports default to PDF, SVG and PNG; repeat `--formats` to select
  formats. Use a new or empty output directory to preserve earlier evidence.
- `--judge` enables action and failure annotations using `ANALYSIS_MODEL`,
  `ANALYSIS_BASE_URL` and `ANALYSIS_API_KEY`. Optional `--model`, `--base-url`,
  `--api-key` and `--cache-dir` map to the API's analyzer options; prefer the
  environment variable for the key.
- Explicit provider options enable judging just as they do in the API; environment
  variables alone do not opt a default analysis into model calls.
- Custom analysis plugin composition is available through Python.

### `report`

```bash
alphadiana report results/
```

Rebuilds the `RunSummary` (accuracy, mean score, Pass@k, Avg@k, per-category breakdowns)
directly from the JSONL result store, without re-running any tasks.

### `batch`

```bash
alphadiana batch configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml \
  -o data.config.max_tasks=1 -o num_samples=1
alphadiana batch configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml \
  --parallel -o data.config.max_tasks=1 -o num_samples=1
```

These commands make real provider requests but bound each input to one task; without
the overrides, both configs load their full selected split.

- The `BatchRunner` (`alphadiana/workflows/batch_runner.py`) runs each config with
  its own `Runner` and `setup`/`run`/`teardown` lifecycle.
- Sequential mode isolates failures: a failed config yields `None` and the others
  continue.
- `--parallel` uses a `ThreadPoolExecutor`.

### `env`

```bash
alphadiana env
```

Reports ROCK service status (admin, proxy, redis, docker) and ownership, and prints the
commands to start anything that is down. See [ROCK bring-up](../getting-started/installation.md#rock-bring-up-for-rock-backed-configs)
for the service setup sequence. DirectLLM and self-managed native paths skip it.

### `list-benchmarks`

```bash
alphadiana list-benchmarks
```

Calls the shared `load_builtin_benchmarks()` loader and lists the resulting
registry names. The [Benchmarks inventory](../benchmarks/) explains each value
and its expected scorer/runtime contract.

## The `-o` override syntax

Any config field can be overridden on the command line with `-o a.b.c=value`. The flag is
repeatable. Each override is parsed into a nested dict by `parse_override` and merged with
`deep_merge` (both in `alphadiana/workflows/config/experiment_config.py`) after the YAML is
loaded, so overrides win.

```bash
alphadiana validate configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  -o agent.config.temperature=0.6 \
  -o data.config.max_tasks=1 \
  -o max_concurrent=2
```

Values are **auto-cast** by `parse_override()` in
`alphadiana/workflows/config/experiment_config.py`: `true`/`false` become booleans,
integer-looking strings become `int`, decimal strings become `float`, everything else stays
a string. To force a string, supply a non-numeric value.

The dotted path mirrors the YAML structure exactly:

| Override | Effect |
|----------|--------|
| `-o agent.config.temperature=0.6` | Sets `agent.config.temperature`. |
| `-o benchmark.config.subset=diamond` | Sets a benchmark config key. |
| `-o max_concurrent=4` | Top-level concurrency. |
| `-o run_id=my-experiment` | Names the run (see conventions below). |
| `-o sandbox.config.rock_image=...` | Sandbox config key. |

> [!WARNING] **Do not override fixed-protocol parameters**
> Do not use `-o` to change reasoning controls or `max_tokens` on runs whose protocol fixes
> them (e.g. `agent.config.enable_thinking`, `agent.config.max_tokens`). Those are the
> experimental variable, not plumbing; a downscaled run must use a distinct `run_id` with an
> explicit suffix.


### `--redo-all`

```bash
alphadiana compute configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml --redo-all \
  -o run_id=redo_demo_aime_directllm_t1_k1 \
  -o data.config.max_tasks=1 -o num_samples=1
```

By default `compute`/`run` resumes from the checkpoint: any task with an existing
valid-scored record is skipped.

- `--redo-all` sets `overrides['redo_all'] = True`, which bypasses the checkpoint and
  re-runs every `(task, sample_index)` work item in a new or untracked run.
- Existing tracked histories refuse in-place redo; choose a distinct new `run_id`, as
  in the example above.

Checkpoint rules:

- Checkpoint state lives in the result JSONL itself, not a separate file. A work item
  is complete when its record's `infer_score_status` is `valid_scored`.
- Timeout outcomes recorded as scored-zero `valid_scored` samples count as complete;
  qualifying older timeout records are normalized on load.
- Continuous-score and native failures keep their benchmark-specific validity rules.
- Non-timeout provider or runtime errors, context overflow, taint and unresolved
  no-answer rows remain incomplete. They can be retried only when their attempt has an
  attributable terminal record.
- A tracked admission without such a record refuses resume before setup; a free lease
  is not proof that no effect occurred.

See [runner resume behavior](../architecture/engine-and-runner.md).

## `run_id` conventions

`run_id` namespaces every output of a run. If left blank it defaults to `uuid4().hex[:12]`
(`ExperimentConfig.__post_init__`), and any `/` in the value is replaced with `_` so the id
is always a safe path segment.

Given `run_id: my-run`, the result store (`alphadiana/results/store.py`) writes:

```
results/
  my-run.jsonl                     # one JSON line per (task_id, sample_index)
  my-run/
    run_manifest.json              # expected counts, task ids, config metadata
    artifacts/<task_id>/           # per-task artifacts
    tasks/<task_id>.json           # JSON list of sample records, even when num_samples=1
    lifecycle/                     # per-item lifecycle event logs
    status/                        # dashboard.txt and status files
```

Each JSONL record embeds the problem, `ground_truth`, `predicted` (the response answer),
`correct`, `score`, the (normalized) trajectory, token usage, and a `score_status`. See the
[Result Store](../architecture/scoring-and-results.md) page for the full record shape.

## `num_samples` conventions

`num_samples` (default `1`) controls how many samples are drawn per task. The work list is
the cartesian expansion `[(task, si) for task in tasks for si in range(num_samples)]`, so a
30-task benchmark at `num_samples=4` produces 120 work items.

The choice also changes the reported metrics:

| Setting | Metrics |
| --- | --- |
| Binary-scored tasks, independent samples | Empirical Pass@k (fraction of tasks with at least one correct sample) and Avg@k (mean per-task correct fraction) |
| Cross-sample or cross-task memory (shared native state) | Sequential Any@k / Mean@k |
| Continuous-score contracts | Benchmark metrics only; no binary metrics |

Stateful sequential/no-retry and resume restrictions are described in
[Runner lifecycle](../architecture/engine-and-runner.md).

There is no validator-enforced benchmark-specific sample count; AIME and GPQA may both
use one or multiple samples. Choose the protocol before the run, keep it fixed across
compared cells, and label the resulting pass@k/avg@k. Checkpoint resume keys off
`completed_sample_ids` when `num_samples > 1` and `completed_task_ids` when
`num_samples == 1`.

## Minimal config shape

A config is YAML with `agent`, `data`, optional `env`, and `scorer` blocks plus top-level
run controls. These names match the Python API. The legacy names `benchmark` (for `data`)
and `sandbox` (for `env`) remain supported, including in dotted overrides. Do not provide
both names for one component in the same YAML document or override layer.

`from_yaml` expands `$VAR`/`${VAR}` from the environment, applies overrides, clears
unresolved placeholders, and fills `api_base`/`api_key`/`model` from
`OPENAI_BASE_URL`/`OPENAI_API_KEY`/`OPENAI_MODEL_NAME` when blank.

```yaml
run_id: my-aime-run

agent:
  name: direct_llm
  version: v1
  config:
    api_base: http://127.0.0.1:8011/v1
    api_key: sk-EMPTY        # any non-"EMPTY" string for local vLLM
    model: gemma-4-31b-it
    temperature: 0.6

benchmark:
  name: aime
  config: {}

sandbox: null                # or {name: rock, config: {...}}

scorer:
  name: numeric
  config: {}

max_concurrent: 4
num_samples: 4
output_dir: ./results
```

Common top-level keys: `run_id`, `max_concurrent`, `num_samples`, `output_dir`,
`redo_all`, `sandbox_retries`, `task_retries`, `task_retry_on_recoverable_only`,
`strict_report`, `strict_isolation`, `metadata`.

> [!NOTE] **Local vLLM API key**
> The validator treats the literal string `EMPTY` (and unresolved `$VAR`) as blank. For local
> vLLM use `sk-EMPTY` or any other non-`EMPTY` string. Rejection applies only
> where the selected adapter requires the field; config validation does not
> establish provider authentication.


For agent-specific config blocks see the harness pages
([direct_llm](../harnesses/direct-llm.md), [zeroclaw](../harnesses/zeroclaw.md),
[opencode](../harnesses/opencode.md), [openclaw](../harnesses/openclaw.md)). For sandbox and
isolation modes see [Benchmark Isolation](../concepts/isolation-and-fairness.md).
