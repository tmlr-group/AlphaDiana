# Package ownership

| Owner | Responsibility |
| --- | --- |
| `api.py`, `command_api.py` | Supported Python composition and command boundary |
| `workflows/`, `workflows/setup/` | Execution, campaign/config orchestration and explicit built-in composition |
| `services/evaluation/` | Evaluation job and sandbox lifecycle, analysis workers and dashboard provider |
| `services/research/` | Research workspace operations and workspace help |
| `results/review/` | Source-linked review, immutable cases and shared workspace storage |
| `benchmarks/`, `data_preprocess/` | Evaluation contracts versus dataset construction |
| `harness/`, `integrations/apollo/` | Agents, native runtime/capture evidence and optional Apollo adapter |
| `scorer/` | Score semantics and answer normalization |
| `measurement/` | Observations, request/evidence measurement and metric registry |
| `results/` | Persistence, artifacts, readers, probability primitives and statistics |
| `analysis/` | Saved-evidence analysis and reports |
| `harness/environments/` | Evaluation-specific session, sandbox and subject container policy |
| `harness/native_program/` | Candidate-only evaluation process policy and evidence transport |

Each capability owns its registry. `workflows/setup/components.py` composes
built-ins explicitly. The public `ad.*` factories and installed provider protocol
remain unchanged; optional Apollo is never needed merely to import Diana.

## Path migration

Bio task, score and knowledge-graph contracts live in `benchmarks/bio/`.
Saved Bio evidence readers live in `results/bio/`. Direct baselines live in
`harness/direct_bio/`, the single-cell MCP server in `harness/pi/`, and the
Apollo score importer in `integrations/apollo/`.

Evaluation implementation imports move from `alphadiana.evaluation_service`
to `alphadiana.services.evaluation` with the same module names. Use the
owner paths for new code. The published Core GUI provider
(`alphadiana.evaluation_service.api`), Core GUI launcher workspace operations
(`alphadiana.research.governance`), public review types and documented Bio
entry points still resolve through compatibility modules. The dashboard
model lookup also accepts pickles that name `alphadiana.evaluation_service.models`.

Version 0.2 removes legacy forwarding namespaces. Use canonical modules directly;
CLI and GUI presentation belong to the separately installed Core applications.
Historical Python pickles require their original approved environment. JSON wire
schemas and supported public capture/native API versions are unchanged. See the
[breaking migration](../docs/migrations/0.2-canonical-layout.md).
