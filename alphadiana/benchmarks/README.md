# Benchmark task contracts

Benchmark adapters load task sets and define execution and scoring contracts.
The registry selects a benchmark by name and the command API exposes catalog
operations. Registry entries include named suites and adapters for externally
supplied task collections.

- [ALE-Bench](ale/README.md) owns the benchmark, scorer and native evaluator.
- [SkyDiscover task adapters](skydiscover/README.md) document prepared catalogs and upstream task-directory evaluation under historical EvoX keys.
- [Harbor task adapter](harbor_single_file/README.md) binds externally supplied single-file tasks to their Podman verifier.

See [task suites and adapters](../../docs/benchmarks/README.md) for configuration
keys, scorers and input guides. Use [extensions](../../extensions/README.md) to
install the existing GEARS, PerturbHD and robotics suites.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aime/`](aime/README.md) | Load AIME contest questions with task IDs, problem statements and integer answer keys for numeric scoring. |
| [`ale/`](ale/README.md) | Own the ALE-Bench task loader, scorer, default Docker evaluation and native macOS implementation. |
| [`ale_native/`](ale_native/README.md) | Preserve legacy imports and module commands by forwarding to ale/native/. The isolated worker still uses this entry point. |
| [`custom/`](custom/README.md) | The custom benchmark adapter loads local task records for evaluations that use an application-supplied task set. |
| [`skydiscover/`](skydiscover/README.md) | Load prepared catalogs or selected SkyDiscover task directories through the historical evox_native and evox_problems keys. |
| [`flashinfer_bench/`](flashinfer_bench/README.md) | These modules load kernel benchmark tasks, run candidate code in the designated runtime and produce correctness and timing scores. |
| [`gpqa/`](gpqa/README.md) | Load GPQA questions and prepare multiple-choice tasks and answer labels for evaluation. |
| [`hle/`](hle/README.md) | Humanity's Last Exam benchmarks |
| [`imo/`](imo/README.md) | Load competition problems and retain their expected answers. |
| [`math_optimization/`](math_optimization/README.md) | Task packaging, worker routing, candidate evaluation and scoring live here. |
| [`mmmu_pro/`](mmmu_pro/README.md) | Load multimodal questions and prepare image-bearing tasks and answer choices for evaluation. |
| [`harbor_single_file/`](harbor_single_file/README.md) | Adapt externally supplied Harbor-format single-file tasks to Diana's task-loader and scorer interfaces. podman.py runs the original verifier in the bound local image. |
| [`skysynth_kvstore/`](skysynth_kvstore/README.md) | benchmark.py loads the pinned KVStore tasks and prepares their public inputs. scorer.py scores the original selected tests. |
| [`swe_bench/`](swe_bench/README.md) | Build tasks from repository issues and score submitted patches using the benchmark's execution protocol. |
| [`terminal_bench2/`](terminal_bench2/README.md) | Load terminal tasks, replay saved attempts and score them using verifier results. |
| [`_source_output.py`](_source_output.py) | Recover complete source from Diana agent responses. |
| [`ale_bench.py`](ale_bench.py) | Compatibility import for the ALE-Bench benchmark and scorer. |
| [`base.py`](base.py) | Benchmark base class and BenchmarkTask dataclass. |
| [`circle_packing_container.py`](circle_packing_container.py) | Circle Packing with candidate-only containers and independent trusted scoring. |
| [`command_api.py`](command_api.py) | Lazy public benchmark catalog, packaging, and evaluation operations. |
| [`evox/`](evox/README.md) | Retain supported catalog imports and the ARC preparation command; implementation lives in skydiscover/. |
| [`sky_harbor.py`](sky_harbor.py) | Forward the published Harbor digest command and imports to harbor_single_file/. |
| [`evox_problems.py`](evox_problems.py) | Compatibility import for the SkyDiscover task adapter registered as evox_problems. |
| [`frontier_cs.py`](frontier_cs.py) | SkyDiscover Frontier-CS algorithmic tasks backed by the official judge API. |
| [`hle_verified.py`](hle_verified.py) | Historical module path for the HLE-Verified benchmark and scorer. |
| [`prepared.py`](prepared.py) | Canonical prepared text datasets with evaluator-private answer bindings. |
| [`registry.py`](registry.py) | Benchmark registrations owned by this capability; no workflow imports. |
| [`review_cases.py`](review_cases.py) | Run immutable reviewed task cases through Diana's existing runner and scorer. |

## Task construction and evaluation

- A benchmark builds the public task projection and binds the scorer/evaluator contract. Protected references remain evaluator-only.
- Register names through this capability registry; explicit built-in composition lives in `workflows/setup/components.py`.
- Prepared dataset construction belongs in `data_preprocess/`. Agent invocation belongs in `harness/`.

## Verification

Use [tests for this capability](../../tests/unit/benchmarks/README.md) to select affected tests.

Parent guide: [Package ownership](../README.md).
