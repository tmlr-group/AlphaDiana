# Native Podman response delivery

Native harnesses can produce large JSON responses containing source, trajectories
and event histories. A successful container exit does not guarantee that Podman
`start --attach` delivered all stdout bytes. A CPU-only replay on Podman 3.4.4
reproduced a clean exit with only 7,766,016 of 41,355,499 bytes received; the
container journal still contained the complete JSON. This reproduces the failure
mechanism, not the missing inner exception of the historical incident.

Each invocation now also writes a **host-owned conmon k8s-file spool** inside a
private 0700 directory, with a 0600 file. Neither is mounted into the agent
container. Existing pinned images work without rebuilding. Process-mode execution
keeps its existing transport.

If attach stdout is valid JSON, the existing path is unchanged. If decoding
fails, recovery requires all of the following:

- Successful attach command and exactly one inspected container matching this
  invocation's generated name and execution label.
- Exited state, integer exit code zero, no OOM and no restart.
- An owned regular spool file, without symlinks, hardlinks or public permissions.
- Complete conmon record framing and a final stdout record.
- Attach stdout is an exact prefix of the reconstructed output; unrelated or
  contaminated output cannot be silently replaced.
- Valid complete JSON, followed by the existing answer, finish reason and native
  training-capture validations.

Successful recovery adds `response_json.transport_delivery` with the spool
SHA-256, byte count, received character count, source and `resampled: false`.
This checksum identifies the reconstructed bytes; it is not a new model or
evaluator attestation. No model call, tool call or judge is rerun. Nonzero exits,
timeouts, corrupted/incomplete files and identity mismatches still fail closed.
Errors expose a sanitized inner exception type (and a JSON-position attribute),
not raw exception text that could leak credentials.

The spool is disposable and removed with the task workspace after the response
is decoded or an error is raised. It is not a persistent archive, a recovery
source for previously deleted containers, or a replacement for protected
evaluation. No benchmark criteria or optimization feedback boundaries change.

## CPU-only validation

```sh
python -m pytest -q tests/unit/harness/test_native_delivery.py
DIANA_DELIVERY_TEST_IMAGE=sha256:<installed-pinned-image> \
  python -m pytest -q tests/integration/test_native_delivery.py
```

The integration profile runs real disposable containers without model/network
access. It deterministically truncates attach delivery after execution and checks
both successful recovery and rejection of nonzero exits. An optional protected
`DIANA_DELIVERY_TEST_PACKET` path replays a captured JSON packet without adding
its content to the repository. These checks do not constitute a model experiment
or an official benchmark evaluation.

Related: AlphaHebe issue #125 and the overlapping transport work in Diana #192.
