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
| `analysis/` | Saved-evidence analysis and reports |
| `cli/`, `dashboard/` | Supported compatibility boundaries to installed Core application providers |
| `engine/` | Supported execution facades and concrete environment transports |

Each capability owns its registry. `workflows/setup/components.py` composes
built-ins explicitly. The public `ad.*` factories and installed provider protocol
remain unchanged; optional Apollo is never needed merely to import Diana.

## Path migration

Supported engine, native and old internal Python imports remain aliases to their
canonical owners. They share class identity, mutable registries and monkeypatch
targets. See the [complete final migration](../docs/migrations/issue-139-final-layout.md)
for exact paths, retained pickle names and installer/config compatibility.
Earlier historical removals are documented in the issue and versioned refactor
records; they are not newly reintroduced by this migration.
