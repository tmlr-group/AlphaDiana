# Package ownership

| Owner | Responsibility |
| --- | --- |
| `api.py`, `command_api.py` | Supported Python composition and command boundary |
| `workflows/`, `workflows/setup/` | Execution, campaign/config orchestration and explicit built-in composition |
| `evaluation_service/` | Job, sandbox and service lifecycle |
| `benchmarks/`, `data_preprocess/` | Evaluation contracts versus dataset construction |
| `harness/`, `integrations/apollo/` | Agents, native runtime/capture evidence and optional Apollo adapter |
| `scorer/` | Score semantics and answer normalization |
| `measurement/` | Observations, request/evidence measurement and metric registry |
| `results/` | Persistence, artifacts, readers, probability primitives and statistics |
| `results/review/` | Saved review state, cases, and the SQLite transactions shared with research |
| `analysis/` | Saved-evidence analysis and reports |
| `harness/environments/` | Evaluation-specific session, sandbox and subject container policy |
| `harness/native_program/` | Candidate-only evaluation process policy and evidence transport |

Each capability owns its registry. `workflows/setup/components.py` composes
built-ins explicitly. The public `ad.*` factories and installed provider protocol
remain unchanged; optional Apollo is never needed merely to import Diana.

## Path migration

Version 0.2 removes legacy forwarding namespaces. Use canonical modules directly;
CLI and GUI presentation belong to the separately installed Core applications.
Historical Python pickles require their original approved environment. JSON wire
schemas and supported public capture/native API versions are unchanged. See the
[breaking migration](../docs/migrations/0.2-canonical-layout.md).
