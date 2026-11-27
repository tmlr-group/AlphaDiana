# Package ownership

| Owner | Responsibility |
| --- | --- |
| [`api.py`](api.py), [`command_api.py`](command_api.py) | Supported Python composition and command boundary |
| [`workflows/`](workflows/README.md), [`workflows/setup/`](workflows/setup/README.md) | Execution, campaign/config orchestration and explicit built-in composition |
| [`services/evaluation/`](services/evaluation/README.md) | Evaluation job and sandbox lifecycle, analysis workers and dashboard provider |
| [`services/research/`](services/research/README.md) | Research workspace operations and workspace help |
| [`results/review/`](results/review/README.md) | Source-linked review, immutable cases and shared workspace storage |
| [`benchmarks/`](benchmarks/README.md), [`data_preprocess/`](data_preprocess/README.md) | Evaluation contracts versus dataset construction |
| [`harness/`](harness/README.md), [Apollo harness](harness/apollo/README.md) | Agents, native runtime/capture evidence and optional Apollo adapter |
| [`scorer/`](scorer/README.md) | Score semantics and answer normalization |
| [`measurement/`](measurement/README.md) | Observations, request/evidence measurement and metric registry |
| [`results/`](results/README.md) | Persistence, artifacts, readers, probability primitives and statistics |
| [`analysis/`](analysis/README.md) | Saved-evidence analysis and reports |
| [`harness/environments/`](harness/environments/README.md) | Evaluation-specific session, sandbox and subject container policy |
| [`harness/native_program/`](harness/native_program/README.md) | Candidate-only evaluation process policy and evidence transport |

The [Bio and robotics extensions](../extensions/README.md) build separate wheels.
The [benchmark catalog](../docs/benchmarks/README.md) lists the supported suites
and indicates when to install a companion.

Each capability owns its registry. `workflows/setup/components.py` composes
built-ins explicitly. The public `ad.*` factories and installed provider protocol
remain unchanged; optional Apollo is never needed merely to import Diana.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`analysis/`](analysis/README.md) | Use `ad.analyzer(...)` to compose measurements and export their results. |
| [`audit/`](audit/README.md) | Bounded audit/repair rounds, trusted candidate verification, and separately reported audit outcomes. |
| [`benchmarks/`](benchmarks/README.md) | Benchmark adapters load task sets and define execution and scoring contracts. |
| [`data_preprocess/`](data_preprocess/README.md) | This package owns reproducible public/private dataset preparation, manifests, and readers. |
| [`harness/`](harness/README.md) | Direct LLM, Apollo, DeepSeek, OpenClaw, OpenCode, Pi, Studio, SWE-agent, Terminus 2, and ZeroClaw own their runtime adapters. |
| [`integrations/`](integrations/README.md) | The Apollo harness implements execution. |
| [`measurement/`](measurement/README.md) | Diana owns the protected measurement contract, calibration manifests, HLE dataset projection, judgment runtime, candidate Python sandbox, scoring, and coverage reports. |
| [`results/`](results/README.md) | ResultStore writes attempt records. |
| [`scorer/`](scorer/README.md) | Scorers convert candidate output to scores and reasons under a declared contract. |
| [`services/`](services/README.md) | Evaluation owns Diana's job lifecycle, analysis workers and GUI provider. |
| [`testing/`](testing/README.md) | Native model fixture supplies deterministic model responses for local tests. |
| [`workflows/`](workflows/README.md) | Workflows combine agents, benchmarks, scoring and persistence into runs and campaigns. |
| [`_extensions.py`](_extensions.py) | Discover optional Diana companions without importing their implementations. |
| [`_registry.py`](_registry.py) | Existing typed registration mechanics; no built-ins or orchestration imports. |
| [`api.py`](api.py) | Typed composition over the same registries and Runner used by the CLI. |
| [`command_api.py`](command_api.py) | Public evaluation command operations, independent of presentation frameworks. |
| [`evaluation_service.py`](evaluation_service.py) | Keep the versioned dashboard provider import used by the Core GUI. |
| [`research.py`](research.py) | Keep the workspace backup and restore import used by the Core GUI launcher. |
| [`review.py`](review.py) | Public review types backed by the saved-evidence review package. |

## Supported entry points and ownership

- Compose supported Python components through `import alphadiana as ad`; use `command_api.py` for presentation-independent command operations.
- Factories describe components before runtimes start. `workflows/setup/` loads built-ins explicitly while optional companion/runtime imports stay deferred.
- Use the capability map to locate behavior before editing compatibility exports. Preserve established imports and serialized object identities.

Parent guide: [AlphaDiana repository](../README.md).
