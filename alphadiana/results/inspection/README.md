# Offline evidence inspection

This package converts retained run evidence into an information-flow graph.
It records explicit source identities, data dependencies, timing and coverage
gaps. List order alone never establishes causality.

## Entry point and inputs

Call [Artifacts.information_flow](../artifacts.py) to inspect a saved record.
Artifacts resolves retained files and asks the owning harness to read native
archives. [graph.py](graph.py) then combines the resulting events with normalized
trajectories, workflow evidence and captured requests.

Use `build_information_flow(record, evidence, adapter=...)` directly when those
inputs are already loaded. An adapter projects saved evidence into graph events.
It must not run an agent or invent missing tool identities.

## Contents

| File | Responsibility |
| --- | --- |
| [graph.py](graph.py) | Build graph nodes, explicit edges, coverage diagnostics and related-node selections. |
| [timing.py](timing.py) | Derive recorded intervals, overlaps and observed dependency-path timing. |
| [provider_capture.py](provider_capture.py) | Read task-bound request captures and attribute retained native context conservatively. |
| [provider_exchanges.py](provider_exchanges.py) | Project retained provider exchanges while keeping produced and supplied data distinct. |
| [native_messages.py](native_messages.py) | Project completed native messages using explicit tool-call identities. |
| [terminal_verification.py](terminal_verification.py) | Project retained verifier feedback without reading external metadata paths. |

`provider_capture.py` reads existing captures. Runtime capture production belongs
to [harness/proxies](../../harness/proxies/README.md) and
[harness/capture](../../harness/capture/README.md).
Persisted trace normalization remains in [results/trace.py](../trace.py).

These projections are shared by harness evidence readers, domain extensions and
analysis. Keep this package independent of analysis, dashboards and workflow
composition. Rendering and statistical reports belong to
[analysis](../../analysis/README.md).

## Verification

Existing tests cover repeated calls, request attribution, rejected task
identities, native control exits, timing and saved-run reopening:

```bash
python -m pytest -q tests/unit/analysis tests/unit/results
```

Run from the repository root in the
[qualified development environment](../../../docs/development/validation.md).
Bio saved-provider tests also require the Bio extension source or wheel.

Parent guide: [Saved runs and evidence](../README.md).
