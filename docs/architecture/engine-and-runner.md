# Engine & Runner

`Runner` in `alphadiana/workflows/runner.py` is the orchestration boundary. It owns component setup, work-item expansion, checkpoint filtering, dispatch, scoring, persistence, reporting, and teardown.

## Lifecycle

1. `ExperimentConfig.from_yaml()` loads YAML, expands environment references, applies `-o` overrides, and constructs typed component blocks.
2. `ConfigValidator.validate()` checks component compatibility and numeric constraints.
3. `Runner.setup()` acquires the physical result-directory lease before mutation, checks tracked attempts for uncertain outcomes, then calls `register_builtin_components()` from `workflows/setup/components.py`, resolves components and creates the result store and report generator.
4. `Runner.run()` loads benchmark tasks, expands them by `num_samples`, removes checkpoint-complete samples, dispatches the remaining work, scores responses, and persists each outcome.
5. The report generator reads persisted records and the run manifest to produce `RunSummary` and Markdown output.
6. After owned work drains, `Runner.teardown()` releases agent and sandbox resources and the run lease. A torn-down Runner is terminal; create a new Runner for later supported work.

Version 0.2 removes the `engine.*` namespace. Evaluation-specific environment
policy lives under `harness/environments`; generic container and workspace
mechanisms delegate to Core. Candidate-only Python evaluation uses
`harness/native_program`. Official verifier/replay consumers use these explicit
evaluation contracts without importing concrete agent adapters.
The [evaluation service](../../alphadiana/services/evaluation/) owns admission
and directory lifetime. Cancellation records a request and drains active work
before releasing ownership. It does not infer remote-effect termination.

Registration is explicit: adding a backend normally does not change dispatch logic, but it does require importing the module in the matching `load_builtin_*()` function in `workflows/setup/components.py` so its registration call executes. See [Registries](./registries.md).

## Core config

```yaml
run_id: example-run

agent:
  name: direct_llm
  config: {}

benchmark:
  name: aime
  config: {}

scorer:
  name: math_verify
  config: {}

sandbox: null
max_concurrent: 1
num_samples: 1
task_retries: 0
redo_all: false
output_dir: results
```

`num_samples` controls work-item expansion for every benchmark. It defaults to one; use a larger value only when the experiment explicitly requires multiple samples and Pass@k/Avg@k reporting.

## Work items and dispatcher

Each benchmark task becomes `num_samples` work items. Before execution the runner binds a unique `execution_id` and the `sample_index` into a task copy so concurrent attempts cannot share task-local state accidentally.

The normal dispatcher limits concurrency with `max_concurrent`. Sandbox acquisition depends on the backend:

- ordinary backends create or borrow a session without task binding;
- `swebench_container` receives the current `BenchmarkTask`;
- OpenClaw gateway predeployment uses its own pool and quarantines dead sessions rather than requeueing them.

`OpenClawGatewayPool` in `harness/openclaw/gateway_pool.py` owns predeployment,
leases, health probes, replenishment, resets, quarantine, and session shutdown.
Runner prepares this pool, acquires a session for each task, persists the outcome,
then releases the session. `harness/openclaw/integrity.py` checks response integrity
before Runner invokes the scorer.

SWE task projection lives in `benchmarks/swe_bench/tasks.py`. Both the sandbox and
the scorer use that schema. Container build hooks live in
`harness/environments/container_runtime/swebench_build.py`; official SWE-bench runtime imports
remain deferred until a build is requested. `utils/swebench.py` and
`utils/rollout_campaign.py` are replaced by these owners and
`workflows/rollout_campaign.py` respectively.

Recoverable task failures may be retried on fresh infrastructure according to `task_retries` and `task_retry_on_recoverable_only`. This retry layer is distinct from checkpoint resume across separate CLI invocations.

A cancellation request wakes the retry wait and stops queued callbacks before
they begin. Active callbacks retain ownership until they finish and release their
resources.

## Checkpoint resume

The result JSONL is the checkpoint source. For the current scorer, `ResultStore.completed_sample_ids()` accepts only records that load as `valid_scored`. Changing the scorer therefore does not silently reuse old scores.

The completion split is:

| Outcome | Checkpoint complete? |
| --- | --- |
| Normally scored response | Yes |
| Supported timeout represented as scored zero | Yes |
| Legacy row with explicit timeout evidence, normalized on load | Yes |
| Provider or context-overflow error | No |
| Runtime/control-plane failure | No |
| Heartbeat or session-taint rejection | No |
| Missing/unobserved verifier reward | No |
| Record produced by another scorer | No |

`redo_all: true` or CLI `--redo-all` bypasses checkpoint skipping for a new or legacy untracked run. Existing tracked attempt histories refuse in-place redo; use a distinct `run_id`. An admitted attempt without an attributable terminal row also refuses resume before setup, regardless of whether its previous lease is free. See [attempt authority](../refactor/issue-139-attempt-authority.md).

## Lifecycle events and live status

The runner emits bounded, redacted lifecycle events for task start, progress, retries, completion, and failure. The terminal renderer and `status/dashboard.txt` consume those events. This live status file is separate from the Core GUI application and from the final Markdown report.

## CLI entry points

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml \
  -o run_id=engine_gpqa_directllm_t1_seq \
  -o benchmark.config.max_tasks=1 -o num_samples=1
python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/gpqa_directllm_qwen35_27b.yaml \
  -o run_id=engine_gpqa_directllm_t1_concurrent \
  -o benchmark.config.max_tasks=1 -o num_samples=1 -o max_concurrent=2
python -m alphacore_cli.evaluation.commands report results
python -m alphacore_cli.evaluation.commands list-benchmarks
```

Use the exact command syntax shown by `python -m alphacore_cli.evaluation.commands --help` in the current checkout if a subcommand changes. Environment and runtime setup are covered by the Getting Started and benchmark runbooks.

## See also

- [Architecture Overview](./)
- [Scoring & Results](./scoring-and-results.md)
- [Observability & Proxies](./observability.md)

## Shared runtime and evidence owners

- `workflows/config/experiment_config.py` resolves provider fields for DirectLLM, OpenCode and ZeroClaw. Their explicit value, EMPTY and environment precedence remains unchanged.
- `harness/environments/container_runtime/swebench_build.py` owns the scoped Podman environment used by both the sandbox and official scorer. Class `_docker_client` hooks remain for their verifier test consumers.
- `harness/environments/rock.py` owns ROCK image/install policy; `rock_ports.py` resolves service ports and ownership.
- `harness/base.py` resolves runtime skill folders against the packaged `harness/skills/` bundle.
- `harness/openclaw/trace.py` parses saved sessions and recovers partial response/reasoning/error evidence.
- `harness/openclaw/security.py` owns gateway token creation and validation; `integrity.py` checks response completeness and request identity.
- `harness/proxies/openclaw.py` owns the gateway-specific SSE/logprob wire protocol. Generic capture remains in `logprob_proxy.py`; their downstream contracts differ.
- `scorer/answer_candidates.py` owns runner answer candidate extraction.
  `harness/attachments.py` owns binary input conversion. These primitives are
  shared by execution and scoring.
- `results/lifecycle.py` appends redacted task lifecycle evidence.

Former internal `utils.*` imports migrate to these owners. No forwarding package remains.

## Dataset, harness, and observation ownership

`benchmarks/` owns dataset loading, task projection, and benchmark-specific
scoring/replay. `harness/` owns agent execution and response projection. Both use
`BenchmarkTask` from `benchmarks/base.py`; that contract does not discover any
concrete dataset. `workflows/setup/components.py` explicitly loads each registry family.
The `benchmarks` package no longer registers GPQA/MMMU merely on import.

Execution adapters live under the executor that runs them: `harness/openclaw/`,
`harness/opencode/`, `harness/zeroclaw/`, `harness/pi/`, `harness/direct_llm/`,
`harness/terminus2/`, and `harness/sweagent.py`. The SWE-bench Docker agent
and its launch resources live in `harness/swebench_docker/`. Native agent image preparation and in-container execution
are shared in `harness/_native/container_runtime.py`. TB2 task-container startup,
workspace commands, verifier execution, snapshots, and cleanup share one owner:
`harness/environments/terminal_bench2.py`. Official replay uses that owner directly and
never imports solver adapters. Controller Dockerfiles live in each agent's
`deploy/` directory because those images also serve reasoning and SWE tasks.

```mermaid
flowchart LR
    B["benchmarks: dataset → BenchmarkTask"] --> R["Runner"]
    R --> H["harness: task → AgentResponse"]
    H --> E["harness/environments: task container"]
    S["benchmark scorer / official replay"] --> E
    H --> R
    R --> S
    S --> O["measurement/observations: per-task observations"]
    O --> D["results: saved evidence"]
    D --> M["analysis/measurements: batch tables and figures"]
```

`alphadiana.measurement.observations` holds `EvaluationMetric`, `MetricResult`, the built-in
`AnswerLengthMetric`, and isolated observation execution. Plugins receive copies
of the task, response, and score after scoring. Unserializable observations and
plugin failures are recorded separately, so the primary result remains saveable.
The configuration key `metrics` and saved `evaluation_metrics` /
`evaluation_metric_errors` fields keep their existing meanings.

`analysis/measurements.py` reads saved `Artifacts` and computes batch reliability,
usage, and token/request entropy. It produces measurement tables and figure
specifications for `analysis/export.py`; it does not run per-task plugins.

### Import migration

Old internal entrypoints were removed; update callers as follows:

| Previous path | Current path |
| --- | --- |
| `alphadiana.benchmarks.swe_bench.harness` | `alphadiana.harness.swebench_docker.agent` |
| `alphadiana.benchmarks.swe_bench.sweagent` | `alphadiana.harness.sweagent` |
| `alphadiana.benchmarks.terminal_bench2.harness.<adapter>` | `alphadiana.harness.<executor>.terminal` (OpenClaw/OpenCode/ZeroClaw), `direct_llm.terminal`, `terminus2.agent`, or `pi.harbor` |
| TB2 `harness.common` and `snapshot` | `alphadiana.harness.environments.terminal_bench2` |
| Snapshot functions imported from TB2 `replay` | `alphadiana.harness.environments.terminal_bench2` |
| `alphadiana.metrics.base` / `answer_length` | `alphadiana.measurement.observations` |
| `alphadiana.metrics.registry` | `alphadiana.measurement.registry` |

For example:

```python
from alphadiana.measurement.observations import EvaluationMetric, MetricResult
from alphadiana.measurement.registry import register_metric
```

Custom plugins keep their registry names and configuration. External deep-import
callers must update their paths; their usage is not discoverable from this repo.

### Executor import migration

Internal benchmark-named harness packages are removed. Configuration registry keys
remain unchanged. Import DirectLLMAgent from `alphadiana.harness.direct_llm.agent`;
SWEAgent from `alphadiana.harness.sweagent`; SWEBenchDockerAgent from
`alphadiana.harness.swebench_docker.agent`. Terminus2 execution and its child
job live in `alphadiana.harness.terminus2.agent` and `.job`. The Pi Harbor
harness owns both trial submission and the installed-agent entry point in
`alphadiana.harness.pi.harbor`. The published `.pi.harbor_adapter` and
`.pi.harbor_results` imports resolve there. `.container_patch.agent` resolves
to the SWE-bench Docker agent. `alphadiana.results.harbor` reads saved
Pi JSONL and Terminus ATIF evidence through the result API.
