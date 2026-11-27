# Auditor

The optional Auditor stage checks candidate behavior against a trusted reference.
[stage.py](stage.py) runs the audit and repair rounds. [verification.py](verification.py)
runs probes in verifier containers. [evidence.py](evidence.py) records findings
and their outcomes.

See the [Auditor integration guide](../../docs/benchmarks/kv-auditor.md) for supported
configurations and report outputs.
