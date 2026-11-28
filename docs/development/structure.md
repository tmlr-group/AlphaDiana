# Package structure and review

Use paths to tell readers where a behavior is defined and how to reach it. The
[package map](../../alphadiana/README.md) names the current owners.
The public AlphaDiana package map places its evaluation primitives under
descriptive capability names. Use that convention when it makes the authority
of a file predictable. The preferences below are Diana's application of that
convention. [Public package map](https://github.com/tmlr-group/AlphaDiana/blob/56908aeaf5ebd874b8000eb4842d6be83e7c867e/alphadiana/README.md)

| Preference | How to check it |
| --- | --- |
| Control reading entropy. | Give sibling directories the same level of responsibility. Use task-oriented names such as `results/review` and `harness/apollo`. Record the first useful file, any wrong turns and the final owner for the same lookup before and after a move. |
| Document every tracked directory. | Add a `README.md` that explains what the directory owns, what it produces or stores, and where to start. In the dev repository, `.github/` uses `WORKFLOW.md` as its directory guide; that directory is excluded from public source exports. Link a few actual entry points, artifacts or subdirectories. Keep summaries next to the files they describe and preserve upstream resource instructions. |
| Put a rule with its owner. | Look up the type, persistence or action in the owning package. Trace real callers to that package. Capabilities should run without importing the caller that composes them. |
| Keep interfaces small. | Ask what a caller must supply and know about ordering, errors and cleanup. Reuse a supported entry point. Keep an older public import when a consumer uses it. Test that both imports resolve to the same implementation. |
| Follow Google Python style. | Use descriptive `lower_with_under` packages and functions, `CapWords` classes and explicit module imports in new code. Follow the repository's configured formatter. Keep formatting changes scoped to the edited code. |

For review, first check the requested behavior and affected callers, then check
design, correctness, complexity, tests and style. Google provides rules for
Python code and criteria for review. Diana's package ownership comes from
actual dependencies. [Python Style Guide](https://google.github.io/styleguide/pyguide.html) · [Google code review](https://google.github.io/eng-practices/review/reviewer/looking-for.html)

## Update a preference

When the project owner changes a preference, update its row here and add a
before/after path or caller example to the change. Update the package map if
ownership moves. Update an executable check when the change affects a
dependency or public contract. Keep evidence and the feature map with
[validation](validation.md). Reuse the preference in another Alpha repository
once that repository has a real caller or equivalent check.

Stage new directories and their guides together. Run
`python -m pytest -q tests/contracts/test_repository_layout.py` to check directory
coverage from the Git index. Review the purpose and links as part of the change.

For a review of the SQLite workspace, start at `results/review/storage.py`
for transactions and `results/review/workspace.py` for decisions.
Core loads the provider through `alphadiana.evaluation_service.api`. The
implementation lives in `services/evaluation/api.py`. Research consumes the
shared store and review contracts from `results/review`.

## Workload and format ownership

A named benchmark belongs in the benchmark catalog. Bio and robotics keep
their established configuration keys and ship specialized implementations in
companion wheels. Shared result code owns persistence and reuse. A native
format reader sits with the harness that emits it and can run offline.

## Task-adapter owners

| Previous path | Canonical owner | Retained interface |
| --- | --- | --- |
| benchmarks/evox/ | [benchmarks/skydiscover/](../../alphadiana/benchmarks/skydiscover/README.md) | Catalog imports and the published ARC preparation command remain thin entry points under evox/. |
| benchmarks/sky_harbor/ | [benchmarks/harbor_single_file/](../../alphadiana/benchmarks/harbor_single_file/README.md) | sky_harbor.py preserves the digest command and legacy imports. |
| benchmarks/ale_native/ | [benchmarks/ale/native/](../../alphadiana/benchmarks/ale/native/README.md) | Published prepare/worker module commands remain supported; internal execution uses the canonical native worker. |

Built-in composition, validation scripts and tests import canonical owners.
Registry keys remain stable for existing experiment configurations and saved
records. Compatibility entry points contain no independent task-loading or
scoring implementation.

## Benchmark root consolidation

SkyDiscover owns its Frontier-CS adapter and Circle Packing container scorer.
Shared task contracts, registration, command dispatch and source extraction stay
at the benchmark root. Prepared datasets and frozen review cases are independent
task sources with their own adapters.

The following historical Python module paths were removed. Import their
canonical owners directly; benchmark/scorer configuration keys remain unchanged.

| Removed module | Canonical import |
| --- | --- |
| `alphadiana.benchmarks.ale_bench` | `alphadiana.benchmarks.ale.ale_bench` |
| `alphadiana.benchmarks.evox_problems` | `alphadiana.benchmarks.skydiscover.problems` |
| `alphadiana.benchmarks.hle_verified` | `alphadiana.benchmarks.hle.verified` |
| `alphadiana.benchmarks.frontier_cs` | `alphadiana.benchmarks.skydiscover.frontier_cs` |
| `alphadiana.benchmarks.circle_packing_container` | `alphadiana.benchmarks.skydiscover.circle_packing_container` |

ALE imports its native profile and the shared source extractor directly. Its native profile dispatches
`alphadiana.benchmarks.ale.native.worker`. These source changes produce a new
profile digest. Re-admit tasks with the current installation; previously frozen
profile identities are rejected by the existing source-drift checks.

## Saved-result ownership

The result root owns durable records, trace formats, recovery and score
authority. Offline projections live under
[results/inspection](../../alphadiana/results/inspection/README.md).
Live progress lives with the runner in
[workflows/progress.py](../../alphadiana/workflows/progress.py).
Native archive readers live with the harness that emits their format.

| Previous lookup | Current owner |
| --- | --- |
| `results/information_flow.py`, `flow_timing.py` | `results/inspection/graph.py`, `timing.py` |
| `results/provider_capture.py`, `native_messages.py`, `terminal_verification.py` | Same filenames under `results/inspection/` |
| `results/saved_provider.py` | `results/inspection/provider_exchanges.py` |
| `results/harbor.py` for Terminus2 | `harness/terminus2/evidence.py` |
| `results/harbor.py` for Pi | `harness/pi/harbor_evidence.py` |
| `results/sweagent.py` | `harness/sweagent/evidence.py` |
| `results/progress.py` | `workflows/progress.py` |

Previously, finding a Pi archive reader required following the Pi README back
into `results/harbor.py`, which also contained Terminus2-specific logic.
Now the Pi README points directly to its own archive reader.
Likewise, finding in-flight progress starts with the workflow owner.

Import the current owners directly. The old internal Python paths above were
removed. `Artifacts.information_flow` remains the saved-run entry point;
persisted records, graph fields and benchmark/scorer keys are unchanged.

## Task sandbox naming

The package previously named `harness/environments/` now lives at
[harness/sandboxes/](../../alphadiana/harness/sandboxes/README.md).
Its existing interfaces are `Sandbox`, `SandboxSession` and `SandboxPool`.
They create and reuse task sessions and own reset, replacement and cleanup.
`container_runtime/` remains beside these adapters because it shares their
Podman lifecycle and task-container operations.

Previously, finding session reset or pool replacement started in the generic
environment directory. Now `sandboxes/pool.py` names that responsibility directly.
The corresponding unit tests moved from `tests/unit/harness/environments/` to
`tests/unit/harness/sandboxes/`.

Internal imports and generated task CLI invocations use
`alphadiana.harness.sandboxes`. The old Python package path was removed;
external callers of that internal path must update their imports.
Configuration fields such as `env` and registered backend names remain unchanged.
Historical release manifests retain the paths captured in their frozen source.

## Robotics and response evidence owners

Robotics runtime implementations now live in the companion payload under
`harness/apollo/robotics/`. Episode scoring lives in `scorer/robotics.py`;
offline outcome summaries live in `results/inspection/robotics.py`.
Previously, agent and scorer discovery both imported the combined
`integrations/apollo/robotics.py` facade and registered both families.
Registration now imports each canonical owner separately.

The published robotics facade and `robot_pi`, `direct_vla` and `robotics_worker`
entry points retain their existing objects and commands. Internal `_robotics`,
`robotics_gate`, `robotics_slots` and `robodojo_layouts` imports moved to the
canonical runtime. Update callers of those internal paths. The worker remains
an isolated child process; deadlines, GPU leases, cleanup and native scoring
contracts are unchanged. Provenance still covers the worker payload and the
protocol package imported by its child interpreter.

Response trajectory projection moved from `harness/proxies/preservation.py`
to `harness/response_evidence.py`. Shared artifact aliases moved to
`results/artifact_manifest.py`, so result persistence no longer imports a
network proxy package for metadata. The old internal preservation path was
removed. Projection fields and artifact bytes are unchanged.

Four graph, timing, provider-capture and terminal-flow test files moved from
`tests/unit/analysis/` to `tests/unit/results/`. Protected Bio scoring tests now
live in `tests/unit/scorer/bio/`; CellOracle baseline tests live in
`tests/unit/harness/`. Owner-scoped test commands now include these checks.


## Dataset and subject locality

DeepResearch dataset preparation lives in `data_preprocess/deepresearch/`.
It covers research/search benchmark exports; `services/research/` remains the
interactive workspace. Builder command keys and serialized dataset identities
are unchanged. The old internal `data_preprocess.research` package was removed.

| Previous lookup | Canonical owner |
| --- | --- |
| `data_preprocess/prepare_aime.py` | `data_preprocess/math/aime.py`; the published root import re-exports the builder. |
| `harness/studio.py`, `studio_generation.py` | `harness/studio/agent.py`, `generation.py` |
| `harness/sweagent.py`, `sweagent_evidence.py` | `harness/sweagent/agent.py`, `evidence.py` |

Previously, an AIME builder lookup started beside shared serialization modules;
now it starts under math. SWE-agent runtime and archive reading now share a
subject directory while retaining independent imports. Studio generation
admission sits beside its adapter and remains usable by workspace services.

The StudioAgent and SWEAgent package exports preserve public class imports and
historical pickle lookup. Internal helper imports and private monkeypatches use
the canonical modules. Importing saved SWE-agent evidence does not load its
runtime. Shared SDK storage, generic tabular builders and result persistence
remain at their existing owners.
