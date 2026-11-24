# Command provider API

`alphadiana.command_api.COMMAND_API_VERSION` is `1`. The module has no import-time
runtime or filesystem side effects and does not import a command parser. It
owns config loading, validation, preflight, runner cleanup, saved reports, and
environment diagnostics. Presentation clients format results and choose exit codes.

- `load_config(path, overrides=(), redo_all=False)` preserves nested YAML overrides.
- `validate_config(config)` returns `ConfigValidation(errors, warnings)`.
- `preflight_benchmark(config)` returns a Terminal-Bench-2 task count or `None`.
- `run_experiment(config, observer=None)` validates and checks runtime ownership
  before setup. The optional observer receives `validation`, `benchmark`, and
  `runtime` events. Every created runner is torn down, including setup failures.
  Invalid config, benchmark preflight, and ROCK preflight have distinct exceptions.
- `run_batch(paths, overrides=(), parallel=False, observer=None)` validates the
  entire batch before constructing its runner. It preserves the prior batch policy.
- `saved_reports(directory)` returns ordered `SavedReport` values, including empty
  files; `environment_status()` retains checkout-derived ROCK ports, ownership,
  `ALPHADIANA_ROCK_ROOT=ref/ROCK`, and the existing Redis-container default.
- `registered_benchmarks()` and `analyzer(...)` expose the existing registry and
  public analyzer without loading those providers on module import.

Compute treats Docker health as diagnostic, as before; environment status requires
every reported service and ownership check to pass. Strict report failure remains
in the run summary so the client can display the result before returning failure.
No CLI or service caller can omit the validation/preflight steps inside
`run_experiment`. These APIs do not add filesystem isolation to solver execution.

`alphadiana.workflows.single_rollout.run_single` preserves the previous single-task
API and fresh-run requirement. `alphadiana.workflows.campaign_api` version `1` exposes
ordered `select_runs` and `materialize_runs`, as well as existing campaign queries
and renderers. The manifest default remains
`configs/experiments/macro_runs/swe_bench_verified_sweagent_qwen35_27b_campaign.yaml`, relative
to the caller's working directory. Materialization defaults to
`generated/rollout_campaigns/<campaign_id>`, writes executable scripts, and retains
the prior overwrite behavior. Preflight still evaluates the full manifest.

`alphadiana.measurement.commands.MEASUREMENT_COMMAND_API_VERSION` is `1`:
`build_dataset_from_files` takes explicit `(source, Path)` solver records;
`evaluate_from_files` and `calibrate_from_files` default to three repeats.
Calibration accepts an explicit `api_key`; it does not read credential environment
variables. The CLI keeps `--api-key-env=OPENAI_API_KEY`. Data preparation retains
`dataset_path=skylenage/HLE-Verified`, validates protected source bindings, and uses
the existing file formats and scoring rules. `read_solver_records` is public.

`alphadiana.data_preprocess.bio.command_api.BIO_COMMAND_API_VERSION` is `1` and
lazily exposes the existing PerturbHD operations and `build_snapshot_files`.
The latter persists the evidence payload and provenance using the original
defaults of five records per candidate and a 30-second timeout.

The preparation API (`alphadiana.data_preprocess.command_api`, version 1) exposes
an allowlisted canonical builder catalog. Core's data parsers read suite choices,
format types, and defaults from those builders. The analysis command API
(`alphadiana.analysis.command_api`, version 1) provides `action_space`,
`behavior_insights`, and `gpqa_trajectories`, returning paths after persisting the
original reports. Metric selection and default corpus recipes remain in Diana.
The benchmark command API (`alphadiana.benchmarks.command_api`, version 1) exposes
EvoX catalog preparation, math pack materialization, and saved-case evaluation.

All operator parsers now live in Core; Diana keeps lazy compatibility forwards.
Runtime worker protocols, harness deployment helpers, and bundled tool skills
remain with their provider. In particular, the exported math pack keeps the exact
`python -m math_task.evaluate` flags and report format using a dedicated worker
and the shared evaluator implementation, independent of all installed Alpha apps.
