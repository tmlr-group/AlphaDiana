# Saved runs and evidence

ResultStore writes attempt records. Artifacts reopens and rescores saved runs.
Status and statistics define how saved attempts become scores and report
inputs.

[Harbor evidence](harbor.py) reads saved Pi and Terminus trials.
[OpenCode](../harness/opencode/README.md)
and [OpenClaw](../harness/openclaw/README.md) own their native archive readers.
The [Bio extension](../../extensions/bio/src/alphadiana_bio/_diana/results/bio/README.md)
reads saved Bio observations and materializes score evidence. The [robotics episode scorer](../../extensions/robotics/src/alphadiana_robotics/_diana/scorer/README.md)
uses the shared result records for persistence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`review/`](review/README.md) | Follow the review workspace example to open saved run evidence or freeze a regression case. |
| [`artifacts.py`](artifacts.py) | Reopenable run evidence and append-only, provenance-linked rescoring. |
| [`attempts.py`](attempts.py) | Required subject-attempt admission; terminal authority stays in result JSONL. |
| [`flow_timing.py`](flow_timing.py) | Timing derived from recorded graph intervals and explicit dependency edges. |
| [`harbor.py`](harbor.py) | Read saved Harbor trial evidence for offline result analysis. |
| [`information_flow.py`](information_flow.py) | Evidence-based behavior/data graphs; list order never implies causality. |
| [`lifecycle.py`](lifecycle.py) | Small JSONL lifecycle event helper for long-running task rows. |
| [`logprobs.py`](logprobs.py) | Canonical raw/compact logprob conversion and top-K entropy primitives. |
| [`native_messages.py`](native_messages.py) | Project completed structured native messages using explicit tool identities. |
| [`paths.py`](paths.py) | Canonical relative names for result files. |
| [`progress.py`](progress.py) | Host-side progress snapshots and a plain-text evaluation dashboard. |
| [`provider_capture.py`](provider_capture.py) | Task-bound request evidence and conservative native-context attribution. |
| [`reader.py`](reader.py) | Readers for persisted ResultStore run artifacts. |
| [`saved_provider.py`](saved_provider.py) | Project retained provider exchanges; produced and supplied data stay separate. |
| [`score_contract.py`](score_contract.py) | Declared continuous benchmark scores, separate from binary correctness. |
| [`statistics.py`](statistics.py) | Latest-attempt selection and canonical sample/coverage/reliability statistics. |
| [`status.py`](status.py) | `is_legacy_timeout_zero_record`: Return whether an old error record should now count as timeout score 0. |
| [`store.py`](store.py) | Append-only JSONL storage for evaluation results. |
| [`sweagent.py`](sweagent.py) | Identify native SWE-agent control exits without counting them as model turns. |
| [`terminal_verification.py`](terminal_verification.py) | Retained Terminal verifier feedback; never read external metadata paths. |
| [`trace.py`](trace.py) | Helpers for writing a stable persisted trace schema. |

## Saved evidence authority

- Writers persist canonical attempt records and artifacts; readers reopen them without regenerating solver output.
- Latest-attempt selection, score validity, and aggregate populations belong here. Analysis and dashboards reuse these decisions.
- Preserve persisted schema compatibility, line/source identities, and the distinction between missing scores and measured failures.

## Verification

Use [tests for this capability](../../tests/unit/results/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
