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
