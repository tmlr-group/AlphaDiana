# Benchmarks Overview

A benchmark in AlphaDiana is a self-registering loader that turns a dataset into
a list of `BenchmarkTask` objects. The runner resolves the loader by name, calls
its `load_tasks(config)`, and feeds each task to the selected harness and scorer.

This page covers the task data model, the registered benchmark names and their
default scorers, how a benchmark is selected from config, and the smoke vs full
convention. Per-benchmark detail lives in the [sibling pages](#per-benchmark-pages).

The registry includes named suites and adapters for externally supplied tasks:

- `sky_harbor` selects a Harbor task-format adapter, not a fixed benchmark suite.
- The `evox_native` and `evox_problems` keys keep their historical names but
  select SkyDiscover task adapters. EvoX itself names a search method; results
  identify the actual selected tasks.

For the opt-in container runtime shared by several benchmark paths, see the [Podman runtime readiness runbook](../harnesses/podman-runtime-readiness.md).

> [!CAUTION]
> **Evidence availability.** This repository does not include `results/` or the
> reviewer-facing `context/` archive. Before citing an exact result or promoting a
> support claim, obtain the matching task JSONs, raw run log, and audit context
> from the release evidence archive.

## The `BenchmarkTask` data model

Every loader emits `BenchmarkTask` instances defined in `alphadiana/benchmarks/base.py`:

| Field | Type | Notes |
| --- | --- | --- |
| `task_id` | `str` | Stable per-benchmark id (e.g. `aime_3`, `gpqa_12`, `tb2_<dir>`). |
| `problem` | `str` | The prompt text shown to the agent. |
| `ground_truth` | `Any` | Polymorphic; shape depends on the benchmark (see below). |
| `metadata` | `dict` | Defaults to `{}`; carries source/category/scoring side data. |
| `attachments` | `dict[str, bytes]` | Defaults to `{}`; images are stored here (e.g. `image_1`). |

### `ground_truth` is intentionally polymorphic

`ground_truth` is typed `Any` and its shape varies by benchmark. Treat it per-benchmark, never as one type:

- **String** for text, multiple-choice, and patch benchmarks: `aime`, `gpqa_diamond`, `hle`, `mmmu_pro`, `imo_answerbench`, `custom`, and the SWE-bench patch.
- **The literal string `"1"`** for `terminal_bench2`: the scorer compares `response.answer.strip() == "1"` against the reward observed by the verifier.
- **Boolean `True`** for `liberopro` and `robocasa`: `native_episode` validates the simulator's completed outcome, rather than matching a planner's answer.

### Robust dataset loading

HuggingFace-backed loaders fetch through `load_dataset_with_retry()` in `alphadiana/benchmarks/base.py`: up to four total attempts (the initial call plus three retries) with exponential backoff (base `2.0s`, cap `60.0s`, jitter) for transient `ConnectionError`/`TimeoutError`. It does not retry `NON_RETRYABLE_DATASET_ERRORS` (`PermissionError`, `FileNotFoundError`, `ValueError`, `OSError`), and a read-only HF cache is converted into an actionable error asking you to set `HF_DATASETS_CACHE`.

## Registered benchmarks and default scorers

A `Benchmark` subclass sets a class attribute `name`, implements `load_tasks(config: dict) -> list[BenchmarkTask]`, and may override `default_scorer()` (the base default is `exact_match`). Registrations use either an explicit `BenchmarkRegistry.register(<name>, <cls>)` call or the `register_benchmark(<name>)` decorator.

### Core built-in benchmarks

| `benchmark.name` | Default scorer | Domain | Source / shape |
| --- | --- | --- | --- |
| `aime` | `numeric` | Reasoning | HF math dataset (e.g. `MathArena/aime_2026`). |
| `gpqa_diamond` | `exact_match` | Reasoning | `fingertap/GPQA-Diamond`; A/B/C/D MCQ. |
| `hle` | `exact_match` | Reasoning | `cais/hle` (gated); multiple-choice / short answer. |
| `hle_verified` | `hle_verified` | Reasoning | `skylenage-ai/HLE-Verified`; deterministic MCQ + protected LLM semantic judging. |
| `imo_answerbench` | `imo_verify` | Reasoning | `Hwilner/imo-answerbench`; [Diana heuristic math-answer scorer](imo-answerbench.md). |
| `mmmu_pro` | `exact_match` | Multimodal | `MMMU/MMMU_Pro`; multimodal MCQ with image attachments. |
| `custom` | `numeric` | Custom | Inline `problems` defined in YAML (`memory_mode` hook supported). |
| `swe_bench` | `swe_bench` | SWE | `SWE-bench/SWE-bench_Verified` (and Verified Mini); ground truth is a patch. |
| `terminal_bench2` | `terminal_bench2` | Terminal | Local task tree; ground truth is `"1"` against container verifier reward. |
| `sky_harbor` | `sky_harbor` | Task-format adapter | [Externally supplied Harbor single-file tasks](sky-harbor.md), verified via their original tests in rootless Podman. |
| `skysynth_kvstore` | `skysynth_kvstore` | Systems | Frozen SkySynth C++ KVStore contract tasks with optional executed regression [Auditor](kv-auditor.md). |
| `ale_bench` | `ale_bench` | Algorithms | Official ALE-Bench heuristic optimization (Docker judge or Apple Silicon native `ahc027` profile). |
| `frontier_cs` | `frontier_cs` | Algorithms | SkyDiscover Frontier-CS C++ algorithmic tasks judged via the official judge API. |
| `flashinfer_bench` | `flashinfer_bench` | GPU Kernels | [Pinned FlashInfer definitions/workloads](flashinfer-bench.md); concurrent Direct generation with serial scoring, verified offline replay and smoke-to-full reuse; GPU acceptance pending. |
| `evox_native` | `evox_native` | Task adapter | [Prepared SkyDiscover task catalogs](evox-native.md) with original verifiers and isolated Python submission. |
| `evox_problems` | `evox_problems` | Task adapter | [Selected SkyDiscover single-file tasks](skydiscover-tasks.md) (static, HotPotQA, Sky Festival, GPU Mode, KernelBench, ARC-AGI-2). |
| `math_optimization` | `math_optimization` | Optimization | [Standalone Non-obtuse Mesh Repair and 1000-robot Warehouse MAPF packs](math-optimization.md) with raw metric feedback. |
| `prepared` | `prepared_answer` | Data Pipeline | Canonical prepared text datasets with evaluator-private versioned grader bindings. |
| `review_cases` | *(frozen task scorer)* | Regression | Immutable reviewed task cases frozen from the [Review Workspace](../workspaces/native-review-workspace.md). |

### Companion extension benchmarks

| `benchmark.name` | Default scorer | Extension | Source / shape |
| --- | --- | --- | --- |
| `gears_perturb` | `gears_perturb` | `alphadiana[bio]` | Norman (2019) K562 Perturb-seq verified replay (`gears`, `cell_mean`, `train_mean`). |
| `perturbhd` | `perturbhd` | `alphadiana[bio]` | Content-bound perturbation discovery with continuous Recall@Budget / Recall@FDR and protected TEST-once ledger. |
| `libero` | `native_episode` | `alphadiana[robotics]` | LIBERO simulator task streams. |
| `liberopro` | `native_episode` / `apollo_robotics_episode` | `alphadiana[robotics]` | Published 16-cell (160-task) catalog; Direct VLA or Apollo planner streams. |
| `robocasa` | `native_episode` / `apollo_robotics_episode` | `alphadiana[robotics]` | RoboCasa365 target50 catalog; Direct VLA or Apollo planner streams. |
| `robodojo` | `apollo_*_episode` | `alphadiana[robotics]` | RoboDojo robot evaluation streams (Apollo Direct VLA, planner, Pi baselines, and trace replay). |

For Bio inputs, start with the [knowledge-graph artifact guide](../../extensions/bio/docs/benchmarks/bio-knowledge-graphs.md)
or the [saved STATE readout precheck](../../extensions/bio/docs/benchmarks/bio-state-readout-precheck.md).

`BenchmarkRegistry` (`alphadiana/benchmarks/registry.py`) keeps a class-level `_registry` dict. `BenchmarkRegistry.get(name)` raises `KeyError` listing the available names if the loader was never imported, and `BenchmarkRegistry.list()` returns the sorted names. Shipped benchmarks use explicit `.register()` calls or `register_benchmark` decorators; both require the owner module to be imported by the deferred loader.

The CLI also provides a quick diagnostic list:

```bash
python -m alphacore_cli.evaluation.commands list-benchmarks
```

This command calls `load_builtin_benchmarks()` from `alphadiana/workflows/setup/components.py`, the same loader used during Runner setup. It lists the complete built-in benchmark registry.

## How a benchmark is selected

Registration is import-side-effect driven. Importing the package does not auto-load every loader, so `register_builtin_components()` in `alphadiana/workflows/setup/components.py` explicitly loads benchmark, scorer, and harness registrations. `Runner.setup()` then resolves the class:

```python
BenchmarkRegistry.get(self.config.benchmark_name)
```

`Runner.run()` then calls `self.benchmark.load_tasks(self.config.benchmark_config)` and writes the resulting per-task metadata into the run manifest. Adding a new benchmark file without adding it to `load_builtin_benchmarks()` would make `get()` raise `KeyError` even though the file exists on disk.

In config, you select the benchmark by its registry-name string:

```yaml
benchmark:
  name: aime          # one of the names in the table above
  config:
    dataset: MathArena/aime_2026
    split: train

num_samples: 4        # top-level runner setting
```

### Common `benchmark.config` keys

These keys are read by the loaders via `config.get(...)`. Not every key applies to every benchmark; see the per-benchmark page for the full set.

| Key | Used by | Meaning |
| --- | --- | --- |
| `dataset` | most HF loaders | HF dataset path/slug (required for several). |
| `data_config` | `aime`, `mmmu_pro` | HF dataset config name. |
| `split` | most HF loaders | Dataset split (default `train` or `test` by loader). |
| `problem_field` / `answer_field` | text loaders | Column names for the prompt / answer. |
| `max_tasks` | all HF loaders | Cap on number of tasks; `0` short-circuits to an empty list. |
| `dataset_index` | most HF loaders | Pin a single row by index (smoke convention). |
| `dataset_indices` | most HF loaders | Select multiple rows; mutually exclusive with `dataset_index`. |
| `seed` | `gpqa_diamond` | Per-task MCQ shuffle seed (default `42`, stable across runs). |
| `category` / `category_field` | `hle`, `imo_answerbench` | Optional category filter. |
| `answer_types` | `hle` | Keep only rows whose answer type is in the list. |
| `task_ids` / `taskset_path` / `include_hints` | `swe_bench` | Instance selection and hint inclusion. |
| `tasks_dir` / `categories` / `task_ids` | `terminal_bench2` | Local task tree and dir-name filters. |
| `problems` | `custom` | Inline list of `{id, problem, answer}` dicts. |

For AIME, `max_tasks` slices the split as `f"{split}[:{N}]"` rather than post-filtering, unless a single index is pinned or the split is already sliced.

Use the official Hugging Face Hub with `HF_TOKEN` for gated `cais/hle`.
For public datasets, see [anonymous mirrors and local snapshots](../getting-started/troubleshooting.md#hugging-face-dataset-loading).
TerminalBench2 reads tasks off disk and needs `tasks_dir` or the
`TERMINAL_BENCH2_DIR` environment variable.

## Smoke vs full convention

Configs under `configs/experiments/macro_runs/` are release experiment definitions. They default to one sample and one worker, but their benchmark selection may still cover a full split. Add `-o benchmark.config.max_tasks=1` for a first smoke and use a fresh `run_id`.

> Smoke-test success means the evaluation path loads tasks, invokes the selected agent mode, and writes scored results. It does not mean the model answered correctly.

For a single-task smoke, pin `benchmark.config.dataset_index=<i>`. Do not also set `max_tasks` together with a sliced split such as `train[16:17]`; pick one selection mechanism.

Common setup for the macro configs:

```bash
# Plain package installation; ROCK users instead use scripts/activate.sh.
source .venv/bin/activate

export OPENAI_BASE_URL=http://127.0.0.1:8011/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

Run a benchmark and (optionally) produce a report:

```bash
python -m alphacore_cli.evaluation.commands run <config.yaml> \
  -o run_id=my_run -o output_dir=./results/my_run -o num_samples=1
alphadiana report ./results/my_run
```

For most macro configs, switching backends only requires changing the three standard environment variables before `python -m alphacore_cli.evaluation.commands run ...`. Some micro configs pin the model in YAML; for those, override `agent.config.model` / `agent.config.api_base` / `agent.config.api_key` with `-o`.

## A note on `memory_mode`

`memory_mode` is a memory-experiment hook, not core benchmark metadata. Only the `custom` loader injects it at load time (`metadata={"memory_mode": ...}`, default `"build"`). The three agentic harnesses read `task.metadata.get("memory_mode", "build")` and special-case `"frozen"` to suppress the post-task memory store. See [Evaluation Axes](../concepts/evaluation-axes.md) and the [harness pages](../harnesses/README.md) for how this ties into the Memory axis.

## Per-benchmark pages

- [AIME](./aime.md)
- [GPQA-Diamond](./gpqa-diamond.md)
- [HLE](./hle.md)
- [MMMU-Pro](./mmmu-pro.md)
- [IMO-AnswerBench](./imo-answerbench.md)
- [SWE-bench Verified](./swebench-verified.md)
- [SWE-bench Verified Mini](./swebench-verified-mini.md)
- [Terminal-Bench 2](./terminal-bench-2.md)
- [Prepared SkyDiscover catalogs (`evox_native`)](./evox-native.md)
- [SkyDiscover Tasks (`evox_problems`, Frontier-CS, GPU Mode, KernelBench)](./skydiscover-tasks.md)
- [FlashInfer-Bench](./flashinfer-bench.md)
- [Harbor task adapter (`sky_harbor`)](./sky-harbor.md)
- [Math Optimization (`math_optimization`)](./math-optimization.md)
- [ALE-Bench (`ale_bench`)](../../alphadiana/benchmarks/ale/README.md)
- [SkySynth KVStore (`skysynth_kvstore`)](../../alphadiana/benchmarks/skysynth_kvstore/README.md) and [KV Auditor](kv-auditor.md)
- [LIBERO-PRO and RoboCasa Direct VLA](../../extensions/robotics/docs/benchmarks/robotics.md)
- [GEARS Perturbation (`gears_perturb`)](../../extensions/bio/docs/benchmarks/gears-perturb.md)
- [Bio PerturbHD (`perturbhd`)](../../extensions/bio/docs/architecture/bio.md)
- [Bio Expression-Profile Prediction (`bio_profile_pred`)](../../extensions/bio/docs/benchmarks/bio-profile-prediction.md)

## ALE-Bench submission evidence

`scorer.config.submission_source` chooses what the ALE judge scores:

| Value | Judged source | Notes |
| --- | --- | --- |
| `workspace` | The workspace file | For single-rollout Pi on Podman, also set `agent.config.workspace_output_file: solution.cpp` to retain only that file, and tell the solver to save `solution.cpp`. A missing or blank file records `no_submission` with no official score; it does not fall back to the final answer. |
| `response` | The final answer | |
| omitted | Workspace when `scorer.config.record_case_results` is true, otherwise the response | Kept for existing recipes; the choice is otherwise independent of `record_case_results`. |

Docker judge records include `score_metadata.source_sha256` of the exact UTF-8
source passed to ALE, `submission_source`, and `submission_path` for a workspace
submission. The displayed `predicted` response is not a source receipt. When case
records are enabled, the planned count and `reported_case_count` are separate;
a returned row, for example a compile-error placeholder, does not by itself
mean that case was executed.

## Where results land

Scored results are written by `ResultStore` (`alphadiana/results/store.py`): one redacted JSON record per `(task_id, sample_index)` appended to `{run_id}.jsonl`, plus per-task JSON sample lists (even when `num_samples=1`), artifacts, and logprob sidecars under `{run_id}/`. See [Scoring & Results](../architecture/scoring-and-results.md) and the per-benchmark pages for reading and reporting on a run.

## Companion wheels

[Bio](../../extensions/bio/README.md) registers `gears_perturb` and `perturbhd`.
[Robotics](../../extensions/robotics/README.md) registers `libero`, `liberopro`,
`robocasa` and `robodojo`. Install the matching companion to run these
existing configurations. Running `alphadiana list-benchmarks` reports suites
available in the active installation.

## Reading and maintaining this section

- Choose a benchmark by its task, preparation, scorer, and runtime requirements. A similar name does not establish the same protocol.
- Keep public feedback separate from protected evaluation references. Link experiment recipes instead of copying them into each page.

Parent guide: [AlphaDiana documentation](../README.md).

## ALE public-best continuation

The native `ale_feedback` loop accepts `solution_start: best` to restore the best
eligible public-scored source and its matching public feedback before every
solve. The default remains `original` for existing configurations. In best mode,
a worse, invalid or missing submission cannot replace the continuation source.

An optimizer may supply `initial_solution` with exactly `task_id`, `source` and
`public`. This requires one matching problem and one sample. The projected public
receipt must match the source SHA-256, score direction and all 50 public cases;
private metadata is rejected. This source is input context, not an extra solve
or a newly judged round. Block selection and private final scoring still use
only that block's freshly submitted, publicly judged rounds. Across harness
updates, Hebe owns the independent run's public-best pool and passes its input
through this same native loop. Resume prefixes retain their consumed rounds;
best continuation restores the best eligible source, rather than the latest.
