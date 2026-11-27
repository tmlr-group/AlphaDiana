# Auditor

The optional Auditor stage checks candidate behavior against a trusted reference.
[stage.py](stage.py) runs the audit and repair rounds. [verification.py](verification.py)
runs probes in verifier containers. [evidence.py](evidence.py) records findings
and their outcomes.

See the [Auditor integration guide](../../docs/benchmarks/kv-auditor.md) for supported
configurations and report outputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`config.py`](config.py) | Opt-in audit budgets, validated before any agent is started. |
| [`evidence.py`](evidence.py) | Decide audit outcomes from evaluator-owned execution receipts. |
| [`kvstore.py`](kvstore.py) | Minimal adaptation of SkySynth's single-machine-kvstore test protocol. |
| [`probe_skeleton.py`](probe_skeleton.py) | Optional compiling starting point for model-authored KV probes. |
| [`reporting.py`](reporting.py) | Display audit completion independently of original benchmark scores. |
| [`stage.py`](stage.py) | Bounded audit, feedback, repair and re-audit through existing Diana agents. |
| [`verification.py`](verification.py) | Disposable, read-only verification of frozen SkySynth-format C++ inputs. |

## Audit outcome authority

- The subject proposes artifacts. Evaluator-owned probe execution decides findings and audit outcomes.
- `config.py` validates budgets before execution; `stage.py` coordinates bounded audit/repair rounds; `verification.py` isolates frozen inputs.
- Record missing or failed verification separately from a passed probe and separately from the original benchmark score.

## Verification

Use [tests for this capability](../../tests/unit/audit/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
