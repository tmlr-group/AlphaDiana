# Package ownership

| Owner | Responsibility |
| --- | --- |
| [`api.py`](api.py), [`command_api.py`](command_api.py) | Supported Python composition and command boundary |
| [`workflows/`](workflows/README.md), [`workflows/setup/`](workflows/setup/README.md) | Execution, campaign/config orchestration and explicit built-in composition |
| [`services/evaluation/`](services/evaluation/README.md) | Evaluation job and sandbox lifecycle, analysis workers and dashboard provider |
| [`services/research/`](services/research/README.md) | Research workspace operations and workspace help |
| [`results/review/`](results/review/README.md) | Source-linked review, immutable cases and shared workspace storage |
| [`benchmarks/`](benchmarks/README.md), [`data_preprocess/`](data_preprocess/README.md) | Evaluation contracts versus dataset construction |
| [`harness/`](harness/README.md), [`integrations/apollo/`](integrations/apollo/README.md) | Agents, native runtime/capture evidence and optional Apollo adapter |
| [`scorer/`](scorer/README.md) | Score semantics and answer normalization |
| [`measurement/`](measurement/README.md) | Observations, request/evidence measurement and metric registry |
| [`results/`](results/README.md) | Persistence, artifacts, readers, probability primitives and statistics |
| [`analysis/`](analysis/README.md) | Saved-evidence analysis and reports |
| [`harness/environments/`](harness/environments/README.md) | Evaluation-specific session, sandbox and subject container policy |
| [`harness/native_program/`](harness/native_program/README.md) | Candidate-only evaluation process policy and evidence transport |

Each capability owns its registry. `workflows/setup/components.py` composes
built-ins explicitly. The public `ad.*` factories and installed provider protocol
remain unchanged; optional Apollo is never needed merely to import Diana.

## Path migration

Bio task, score and knowledge-graph contracts live in
[`benchmarks/bio/`](benchmarks/bio/README.md). Saved Bio evidence readers live
in [`results/bio/`](results/bio/README.md). Direct baselines live in
[`harness/direct_bio/`](harness/direct_bio/README.md), the single-cell MCP server
in [`harness/pi/`](harness/pi/README.md), and the Apollo score importer in
[`integrations/apollo/`](integrations/apollo/README.md).

Use [`alphadiana.services.evaluation`](services/evaluation/README.md) for new
evaluation code. The
[evaluation compatibility imports](services/_compat/evaluation_service/README.md)
support Core GUI, older endpoint checks and historical dashboard model names.
The [research compatibility imports](services/_compat/research/README.md)
support the Core GUI launcher and workspace browser check. The
[review Python API](../docs/workspaces/native-review-workspace.md) and
[Bio compatibility entry points](services/_compat/bio/README.md) also keep
their historical imports.

The [0.2 migration](../docs/migrations/0.2-canonical-layout.md) records the
earlier namespace removals. Use the original approved environment to open
pickles that reference those removed modules. The separately installed Core
applications own CLI and GUI presentation.
