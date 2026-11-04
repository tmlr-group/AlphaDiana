# Native capture handoff API

`alphadiana.harness.capture` is the public reader for Diana's existing Pi and
DeepSeek native episode evidence. It is separate from the cleanup/configuration
operations in `alphadiana.harness.native`. The version gate is cold; the existing
record implementation is loaded when the caller requests `TrainingCapture`.

```python
from alphadiana.harness import capture

if capture.NATIVE_CAPTURE_API_VERSION != 1:
    raise RuntimeError("Unsupported Diana native capture API")

record = capture.TrainingCapture.from_dict(response.metadata["hebe_training"])
material = record.to_dict()
```

The producer remains the native harness's public `Agent.solve()` result. Full
capture is in `metadata.training_capture`; the existing `metadata.hebe_training`
projection omits raw calls. Reading that projection does not recover private
calls: `record.calls` is empty. The returned record does not contain a score or
reward. Official scoring occurs through Diana's scorer and result validity
rules, and Hebe owns its subsequent batch and algorithm validation.

API version 1 preserves the `alphadiana.native-training.v1` wire schema and the
existing `TrainingCapture` class identity. It validates completeness, supported
harness identity, nonempty attempt identity, token/mask/logprob alignment,
native usage counts, model/policy digests and the existing typed fields. It
preserves both legacy sampling-plan projection and detailed sampling settings.
The existing omission/default behavior remains available for historical rows.

Parsing does **not** verify that a claimed policy was actually served, certify a
model, authorize a protected projection, or determine whether a score is valid.
The consumer must compare task/sample/round, policy/model, sampling plan and
publication/attestation with its authorized actual request/server. `declared`
attestation remains `declared`. Hebe additionally requires valid scored results,
complete independent groups and the expected task/sample cardinality before
training. Do not route Hebe's distinct `hebe_model`/`hebe_opencode` producer
variants through this native Pi/DeepSeek reader without a separate compatibility
decision.

The public port deliberately does not export a trainer, training-batch schema,
collector, sampling-policy object or model endpoint. It starts no runtime and
imports neither Apollo nor Hebe. Existing private imports remain available for
Diana's own implementation and white-box tests; downstream consumers should use
this port once the exact new provider artifact and their trust anchors are
coordinated. A source test pass is not an installed producer/consumer acceptance
claim.

See [the issue 139 contract and stage record](../refactor/issue-139-contracts.md)
for the producer inventory, offline artifact sequence and remaining validation.

The [source validation record](../refactor/issue-139-capture-validation.json)
binds the focused Python 3.10/3.13 contracts, retained initial fixture failure,
and pending installed consumer acceptance.
