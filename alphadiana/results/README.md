# Saved runs and evidence

This package owns durable evaluation records, saved artifacts, attempt recovery,
score validity and sample statistics. It contains Python readers and writers;
generated run files live in the configured output directory.

## Start here

- [store.py](store.py): write append-only attempt records and artifact references.
- [artifacts.py](artifacts.py): reopen records, inspect evidence and append a
  provenance-linked rescoring history without rerunning the solver.
- [reader.py](reader.py): load all samples in saved task views and resolve retained files.
- [inspection/](inspection/README.md): derive information-flow graphs and timing
  from recorded evidence.
- [review/](review/README.md): open a review workspace or freeze a regression case.

For an existing run file:

```python
from alphadiana.results.artifacts import Artifacts

source = Artifacts("run.jsonl")
record = source.records()[0]
graph = source.information_flow(record)
```

Inspection reads retained evidence. It does not start a harness or regenerate
model responses. Missing or rejected evidence appears in graph diagnostics.

## Persistence and authority

| Entry | Responsibility |
| --- | --- |
| [artifact_manifest.py](artifact_manifest.py) | Merge artifact file aliases without mutating input metadata or importing a harness. |
| [apollo_boundary.py](apollo_boundary.py) | Share Apollo subject admission and retained boundary evidence checks between benchmarks and harnesses; these checks are not a filesystem sandbox. |
| [attempts.py](attempts.py) | Admit and identify subject attempts; terminal authority remains in result JSONL. |
| [lifecycle.py](lifecycle.py) | Append lifecycle telemetry alongside long-running attempts. |
| [logprobs.py](logprobs.py) | Encode raw or compact log probabilities and compute top-K entropy. Capture and analysis share this format. |
| [paths.py](paths.py) | Validate result identities and construct safe relative result paths. |
| [score_contract.py](score_contract.py) | Interpret declared continuous scores separately from binary correctness. |
| [statistics.py](statistics.py) | Select latest attempts and compute canonical coverage and reliability populations. |
| [status.py](status.py) | Classify saved score/error states and normalize legacy timeout records. |
| [trace.py](trace.py) | Normalize trajectories into the persisted trace schema. |

Analysis and dashboards consume these score and population decisions. They must
preserve the difference between missing scores and measured failures.

## Related owners

Native archive formats stay with their harnesses:
[Terminus2](../harness/terminus2/evidence.py),
[Pi Harbor](../harness/pi/harbor_evidence.py),
[SWE-agent](../harness/sweagent/evidence.py),
[OpenCode](../harness/opencode/README.md) and
[OpenClaw](../harness/openclaw/README.md).
[Workflow progress](../workflows/progress.py) reports in-flight execution.

The [Bio extension](../../extensions/bio/src/alphadiana_bio/_diana/results/bio/README.md)
reads saved Bio observations and materializes score evidence.
The [robotics episode scorer](../../extensions/robotics/src/alphadiana_robotics/_diana/scorer/README.md)
uses the shared result records for persistence.

## Verification

Use the [results test map](../../tests/unit/results/README.md) and
[analysis test map](../../tests/unit/analysis/README.md).
The [validation guide](../../docs/development/validation.md) describes the
qualified environment and optional extension dependencies.

Parent guide: [Package ownership](../README.md).

The robotics companion adds [offline episode summaries](../../extensions/robotics/src/alphadiana_robotics/_diana/results/inspection/README.md).
