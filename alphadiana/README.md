# Package ownership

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
| [`harness/environments/`](harness/environments/README.md) | Evaluation session, sandbox, and subject-container policy. |
| [`harness/native_program/`](harness/native_program/README.md) | Candidate-only process policy and evidence transport. |
| [`integrations/`](integrations/README.md) | Stable integration types; the Apollo harness owns agent execution. |
| [`measurement/`](measurement/README.md) | Execution observations, metric registry, reference-free judgments, calibration, and protected measurement validity. |
| [`results/`](results/README.md) | Attempt persistence, artifacts, readers, probability decoding, latest-sample statistics, and review storage. |
| [`scorer/`](scorer/README.md) | Scorers convert candidate output to scores and reasons under a declared contract. |
| [`services/`](services/README.md) | Evaluation jobs and dashboard provider, research workspace operations, and durable observations. |
| [`testing/`](testing/README.md) | Native model fixture supplies deterministic model responses for local tests. |
| [`workflows/`](workflows/README.md) | Runner lifecycle, campaign/config orchestration, and explicit deferred component composition. |
| [`_extensions.py`](_extensions.py) | Discover optional Diana companions without importing their implementations. |
| [`_registry.py`](_registry.py) | Existing typed registration mechanics; no built-ins or orchestration imports. |
| [`api.py`](api.py) | Typed composition over the same registries and Runner used by the CLI. |
| [`command_api.py`](command_api.py) | Public evaluation command operations, independent of presentation frameworks. |
| [`evaluation_service.py`](evaluation_service.py) | Keep the versioned dashboard provider import used by the Core GUI. |
| [`research.py`](research.py) | Keep the workspace backup and restore import used by the Core GUI launcher. |
| [`review.py`](review.py) | Public review types backed by the saved-evidence review package. |

Parent guide: [AlphaDiana repository](../README.md).
