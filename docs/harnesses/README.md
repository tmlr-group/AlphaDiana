# Harnesses Overview

AlphaDiana provides generic reasoning harnesses, dedicated native executors, and benchmark-specific agent adapters. A harness implements the `Agent` contract; an adapter may bind one of those agents or a custom controller to a benchmark-specific container and verifier flow.

## Generic harness families

| Key | Execution model | Tools | Persistent-memory options |
| --- | --- | --- | --- |
| [`direct_llm`](./direct-llm.md) | Direct OpenAI-compatible provider request | No harness tool loop | None |
| [`opencode`](./opencode.md) | OpenCode CLI on host, Docker, Podman, or SWE-bench task container | OpenCode agent tools | Optional native session chaining, prompt bank, compaction, and freeze workflow |
| [`openclaw`](./openclaw.md) | OpenClaw gateway or local-agent memory path | OpenClaw tools | Optional solve/store path with LanceDB memory |
| [`zeroclaw`](./zeroclaw.md) | Native ZeroClaw CLI in a live sandbox or Podman runtime | ZeroClaw tools | Optional shared HOME, vector recall, and post-solve store turn |

These memory paths are opt-in and now exist in the current source. They are not implied by ordinary fresh-per-task runs, and their transfer-experiment controls must be configured explicitly.

## Additional native executors

| Key | Runtime guide |
| --- | --- |
| `pi`, `deepseek_harness` | [Rootless Podman native agents](native-podman.md) |
| `sweagent` | [Native SWE-Agent on SWE-bench Verified Mini](../benchmarks/swebench-verified-mini.md) |
| `terminus2` | [Native Terminus2 with Harbor on Terminal-Bench 2](../benchmarks/terminal-bench-2.md) |
| `direct_vla` | [LIBERO-PRO and RoboCasa Direct VLA](../../extensions/robotics/docs/benchmarks/robotics.md), [execution through Apollo](direct-vla-native-harness.md), [resident policy execution](resident-direct-vla.md) |

These executors retain their native agent loops. Their guides define runtime
identities, task environments, and verification prerequisites.

## Benchmark-specific adapters

The agent registry also contains:

- `swebench_docker`;
- `terminal_bench2_docker`, `terminal_bench2_openclaw`, `terminal_bench2_opencode`, and `terminal_bench2_zeroclaw`;
- [`terminal_bench2_pi_harbor`](./pi-harbor.md), where Harbor owns the disposable Pi/TB2 runtime and AlphaDiana imports completed evidence for scoring and post-run metrics.

These keys are selectable agents but are not additional generic harness families. Their benchmark runbooks define image, verifier, and artifact contracts.

## Cross-system and workspace adapters

| Key | Scope | Guide |
| --- | --- | --- |
| `apollo` | Evaluates an AlphaApollo workflow as a subject via `EXECUTION_API_VERSION == 1` | [AlphaApollo subject adapter](apollo.md) |
| `studio_llm` | Frozen Studio asset consumer over Core generation (`num_samples=1`, no retries/redo) | [`alphadiana/harness/studio.py`](../../alphadiana/harness/studio.py) |

## Companion extension agents

| Key | Extension | Scope |
| --- | --- | --- |
| `direct_bio` | `alphadiana[bio]` | Direct/offline Bio candidate-score methods (`train_mean`, `gears`, `artifact`, `apollo_run`, `celloracle`, `gwas_prior`). |
| `gears` | `alphadiana[bio]` | Verified-replay GEARS adapter (`gears`, `cell_mean`, `train_mean`) for `gears_perturb`. |
| `direct_vla` | `alphadiana[robotics]` | Planner-free OpenPI VLA policy worker for `liberopro` and `robocasa`. |
| `apollo_robotics` | `alphadiana[robotics]` | Manifest-bound Apollo robot planner execution for `liberopro`, `robocasa`, and `robodojo`. |
| `apollo_robot_pi` | `alphadiana[robotics]` | General robot baselines (`llm-tools`, `pi-coding`) where Pi drives a served Apollo robot episode via MCP tools. |
| `apollo_direct_vla` | `alphadiana[robotics]` | Planner-free RoboDojo execution through Apollo's Direct workflow. |
| `apollo_robotics_replay` | `alphadiana[robotics]` | Diagnostic model-free trace replay for RoboDojo path-equivalence verification. |

## Agent contract

`Agent` in `alphadiana/harness/base.py` defines:

- `setup(config)` once per runner instance;
- `solve(task, sandbox)` once per work item;
- optional `validate_experiment_config(config)` for adapter-owned validation;
- optional `teardown()`.

An adapter that owns its complete task runtime declares `owns_task_runtime` and `runtime_isolation_mode`. The runner consumes those capabilities without special-casing the adapter name.

`solve()` returns an `AgentResponse`. Important fields include `answer`, `raw_output`, `finish_reason`, token/timing data, request/response envelopes, trajectories, sandbox metadata, workspace artifacts, and harness metadata. The scorer, not the harness, produces the universal top-level score.

## Registration

Agent registration is import-triggered. `workflows/setup/components.py` imports all built-in harness and adapter modules before the runner resolves the configured key. The config validator loads only lightweight adapter-local validation hooks. The current complete inventory is maintained in [Registries](../architecture/registries.md).

To add an agent:

1. implement `Agent`;
2. register a stable key;
3. import its module from `alphadiana.workflows.setup.components`;
4. add adapter-local config validation and focused tests;
5. run a real task in the intended container runtime before claiming support;
6. preserve intermediate artifacts needed to review the integration.

## Timeout and checkpoint behavior

Timeouts are not all rerunnable errors. The generic harnesses can emit scored-zero timeout responses with `finish_reason: timeout` and harness-specific metadata. Once scored, these are `valid_scored` and checkpoint-complete. Provider errors, context overflow, control-plane failures, session taint, and other non-timeout failures remain rerunnable.

See [Scoring & Results](../architecture/scoring-and-results.md) for the canonical validity rules.

## Observability

Logprob and trajectory coverage varies by harness and runtime:

- DirectLLM captures provider data directly;
- external CLI harnesses may use the shared logprob proxy;
- OpenCode parses JSON events;
- OpenClaw preserves gateway and local-agent evidence;
- ZeroClaw preserves a bounded native runtime trace plus normalized trajectories.
- Pi-Harbor imports Pi JSON events and Harbor verifier evidence after the task container finishes.

Do not infer capture from config inspection alone. Verify task metadata and sidecars from a real run. Shared proxy mechanics are documented once in [Observability & Proxies](../architecture/observability.md).

## Choosing a path

- Use DirectLLM for a provider baseline without an agent tool loop.
- Use OpenCode for a CLI coding/reasoning agent with selectable host or container controller.
- Use OpenClaw for gateway orchestration or its opt-in local-agent memory path.
- Use ZeroClaw when the native Rust CLI must run inside the benchmark sandbox or current Podman runtime.
- Use a benchmark-specific adapter when the benchmark runbook requires it; do not substitute a generic key solely because the underlying agent name is similar.

## Security boundary

Harness tool controls, prompt filtering, and container execution are separate mechanisms. None alone is a formal security guarantee. Review mounts, network access, secrets, controller mode, task artifacts, and sandbox provenance for the exact run.

- [Podman runtime readiness](podman-runtime-readiness.md)
- [Pi and DeepSeek Harness (rootless Podman)](native-podman.md)
- [Pi native-token SFT and GRPO capture](pi-training.md)
- [Pi runtime settings](pi-runtime-settings.md) and [live progress](pi-live-progress.md)
- [Native response delivery](native-response-delivery.md)

## Reading and maintaining this section

- Select the adapter and prepare its runtime before execution. Each guide names the actual provider, process/container, and credentials it requires.
- Keep candidate execution and trusted verification separate, and preserve cleanup and retained evidence on interruption.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](../development/release-documents.md); navigation alone does not define package contents.

Parent guide: [AlphaDiana documentation](../README.md).
