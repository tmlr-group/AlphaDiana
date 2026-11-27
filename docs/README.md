# AlphaDiana documentation

Start with the [quick start](../README.md#quick-start),
[benchmarks](../README.md#benchmarks),
[harnesses](../README.md#harnesses-axes-and-environments),
[scoring and analysis](../README.md#scoring-metrics-and-analysis), or
[ecosystem overview](../README.md#ecosystem-how-it-fits-together). This index
follows an evaluation from setup through scoring, analysis, and extension.

The [benchmark catalog](benchmarks/README.md) shows the built-in suites and
the [extensions](../extensions/README.md) that supply Bio and robotics.

The directory READMEs route readers to [analysis](analysis/README.md),
[workspaces](workspaces/README.md), [workflows](workflows/README.md) and
[harnesses](harnesses/README.md). Use [validation records](validation/README.md)
to find evidence tied to an earlier run or build.

[Start](#install-and-run) · [Runtimes](#harnesses-and-environments) · [Benchmarks](#benchmarks-and-experiment-design) · [Results](#results-and-analysis) · [Develop](#develop-and-integrate) · [Migrate](#migrations-and-historical-records)

## Install and run

| Guide | What it gives you |
| --- | --- |
| [Installation](getting-started/installation.md) | Verified packages, optional CLI and dashboard, environment setup, provider variables and optional ROCK services. See also [installer entry points](../install/README.md). |
| [Offline Quickstart](getting-started/offline-quick-start.md) | Execute, score and resume a fixture task. Inspect the result files and analyze them through the CLI. |
| [DirectLLM quick start](getting-started/quick-start.md) | Validate YAML, run one AIME task against a configured endpoint and inspect the saved result. |
| [OpenCode walkthrough](getting-started/python-api.md#run-opencode-on-three-aime-tasks) | Build the Podman controller, then run and analyze three tasks with the CLI or Python. |
| [Configuration](configuration/README.md) and [CLI overrides](configuration/cli-and-overrides.md) | Set components, sampling, budgets, run identity, isolation and resume controls. |
| [Single rollout](getting-started/single-rollout.md) and [versioned campaigns](workflows/versioned-campaigns.md) | Execute a controller-facing task or materialize a repeatable run matrix. |
| [Troubleshooting](getting-started/troubleshooting.md) | Diagnose installation, config validation, runtime and result validity failures. |

## Harnesses and environments

A harness owns its model and tool loop. Select an environment that matches its
requirements, then verify the actual runtime binding in the result.

| Runtime type | Start here |
| --- | --- |
| Single API request | [DirectLLM](harnesses/direct-llm.md) is the single-turn baseline. |
| Native agent or gateway | [OpenCode](harnesses/opencode.md), [OpenClaw](harnesses/openclaw.md) and [ZeroClaw](harnesses/zeroclaw.md) have distinct setup and isolation options. |
| Pi or DeepSeek Harness | [Native Podman](harnesses/native-podman.md), [Pi tool protocol](harnesses/pi-mcp-tools.md), [Pi runtime settings](harnesses/pi-runtime-settings.md) and [Pi progress](harnesses/pi-live-progress.md). |
| Benchmark-owned controller | [SWE-Agent for SWE-bench Verified Mini](benchmarks/swebench-verified-mini.md), [Terminus2 on Harbor](benchmarks/terminal-bench-2.md) and [Pi on Harbor](harnesses/pi-harbor.md) describe task images and verifier evidence. |
| Evaluate AlphaApollo as a subject | [AlphaApollo adapter](harnesses/apollo.md) describes the optional public execution provider. |
| Choose an execution boundary | [Harness catalog](harnesses/README.md), [sandboxes and isolation](architecture/sandboxes.md), [Podman guide](harnesses/podman-runtime-readiness.md). |

For a worker that completes execution but fails to return its response, see
[native response delivery](harnesses/native-response-delivery.md). For runtime capture
and request or token evidence, see [observability](architecture/observability.md).

## Benchmarks and experiment design

- [Benchmark catalog](benchmarks/README.md) lists registered task families,
  default scorers and benchmark-specific guides. Start there for AIME, GPQA,
  HLE, IMO-AnswerBench, MMMU-Pro, SWE-bench and Terminal-Bench 2.
- [Math optimization](benchmarks/math-optimization.md),
  [native EvoX](benchmarks/evox-native.md), [robotics](../extensions/robotics/docs/benchmarks/robotics.md)
  and [Bio evaluation](../extensions/bio/docs/architecture/bio.md) cover specialized data, environment
  and verifier requirements.
- [Preset map](../configs/README.md), [experiment provenance](../configs/experiments/README.md)
  and [API acceptance configs](../configs/acceptance/api/README.md) help find
  a checkout-backed workload and the scope of its recipe.
- [Evaluation axes](concepts/evaluation-axes.md),
  [harness-aware evaluation](concepts/harness-aware-evaluation.md) and
  [isolation and fairness](concepts/isolation-and-fairness.md) explain how to
  compare harnesses or interventions under matched task, sampling and budget
  conditions.
- [Config schema](configuration/config-schema.md) describes the supported keys.
  Check the selected benchmark and harness guides for their component-specific
  options.

- [Optional SkySynth KV Auditor](validation/auditor.md) adds executed regression
  probes and repair behind an explicit, default-off switch.

## Results and analysis

| Task | Reference |
| --- | --- |
| Find JSONL, trajectories, per-task artifacts and score validity | [Scoring and results](architecture/scoring-and-results.md) |
| Read completion, retries and lifecycle evidence | [Engine and runner](architecture/engine-and-runner.md), [architecture overview](architecture/README.md) |
| Inspect the evidence contract for AlphaHebe | [Evaluator integration](public-interfaces.md#supply-evaluation-evidence-to-hebe), [native capture API](harnesses/native-capture-api.md) |
| Reopen or rescore existing records | [Reopen and rescore](getting-started/python-api.md#reopen-and-rescore) |
| Compare runs, export figures or extend measurements | [Analysis guides](analysis/README.md), [built-in measurements](getting-started/python-api.md#built-in-measurements), [analysis implementation](../alphadiana/analysis/README.md) |
| Measure energy distance between groups of cells | [Pertpy energy distance](../extensions/bio/docs/analysis/pertpy-energy-distance.md) |
| Label saved behavior using an explicit analysis model | [Optional model judgments](getting-started/python-api.md#optional-model-judgments) |
| Launch and monitor jobs or inspect records in a browser | [Evaluation dashboard](workspaces/dashboard.md), [workspace guide index](workspaces/README.md) |
| Review source-linked outputs and freeze regression cases | [Review workspace](workspaces/native-review-workspace.md), [research workspace](workspaces/native-research-workspace.md) |
| Inspect native observations, tool calls, and execution timing | [Workflow observability](workflows/workflow-observability.md), [observation lifecycle](workspaces/native-observation-lifecycle.md) |
| Set up optional storage or inspect its validation scope | [Optional engine](workspaces/native-optional-engine.md), [beta acceptance](validation/native-beta-acceptance.md) |
| Test energy distance or compare sample-level expression | [Pertpy statistical tests](../extensions/bio/docs/analysis/pertpy-statistics.md) |
| Cluster a saved BioLLM embedding and reopen its UMAP | [BioLLM clustering report](../extensions/bio/docs/analysis/biollm-clustering.md) |

When comparing runs, check the number of planned and valid scored samples,
recorded isolation and evidence coverage. Token, tool and probability
measurements depend on what the selected runtime actually captured.

## Develop and integrate

| Change | Read |
| --- | --- |
| Trace configuration, dispatch, registries and persistence | [Architecture](architecture/README.md), [registries](architecture/registries.md), [package map](../alphadiana/README.md) |
| Add a benchmark or harness | [New benchmark](contribution/new-benchmark.md), [new harness](contribution/new-harness.md), [engineering conventions](contribution/engineering-conventions.md) |
| Embed the CLI's provider operations or native execution | [Command API](architecture/command-api.md), [native harness API](architecture/native-harness-api.md) |
| Consume capture and training trajectory evidence | [Native capture API](harnesses/native-capture-api.md), [Pi training contract](harnesses/pi-training.md) |
| Integrate Bio STATE preflight | [Saved readout precheck](../extensions/bio/docs/benchmarks/bio-state-readout-precheck.md) |
| Exercise source changes or a built wheel | [Source and wheel validation](development/validation.md), [test map](../tests/README.md), [operator scripts](../scripts/README.md) |

## Migrations and historical records

| Document | Scope |
| --- | --- |
| [AlphaDiana 0.2 migration](migrations/0.2-canonical-layout.md), [issue 139 layout](migrations/issue-139-final-layout.md) | Historical import mappings. See the [package map](../alphadiana/README.md#path-migration) for current paths. |
| [Documentation locations](migrations/README.md) | Find the new directory for a former top-level guide. |
| [Dashboard ownership and migration](migrations/dashboard-migration.md) | Provider and presentation responsibilities after the split. |
| [Refactor records](refactor/README.md) | Historical issue scope, staged ownership moves and Linux/A800 qualification. |
| [Validation receipts](validation/README.md), [configuration validation](configuration/release-validation.md), [macOS FP8](validation/macos-fp8-validation.md) | Observed workloads, versions, environments and limits. |
| [Topics readiness](refactor/topics-readiness.md) | Historical Langfuse upstream assessment for issue 179. Use the current workspace guides for review and research. |

Match old evidence to its original artifact identities before using it for
reproduction. Follow the current validation guide to qualify a new candidate.
