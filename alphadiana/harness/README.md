# Harness ownership

`base.py` defines the agent contract. `native.py` is the supported native API;
Pi, DeepSeek and other harness packages own their adapters.

| Owner | Responsibility |
| --- | --- |
| `_native/configuration.py` | Native runtime configuration and validation |
| `_native/invocation.py`, `process.py`, `container_runtime.py` | Invocation, process ownership and container transport |
| `_native/evidence.py`, `_native/deploy/` | Native evidence helpers and packaged bridge resources |
| `capture/records.py` | Policy/model/sampling identities and unchanged capture schema |
| `capture/producer.py`, `endpoint.py` | Real native evidence collection and endpoint checks |
| `capture/legacy_batches.py` | Existing legacy batch projection; not a training engine |
| [`apollo/agent.py`](apollo/agent.py) | Optional public Apollo execution harness |
| `registry.py` | Agent registry state and registration decorators |

`harness.capture` remains the lazy versioned reader. Native bridge resources
live in `_native/deploy`. [Apollo](apollo/README.md) lives under the harness;
its existing import and serialized names are supported by the compatibility path.
`environments/` owns evaluation-specific session policy; reusable process,
workspace and container mechanisms are provided by Core. `native_program/`
owns the candidate-only evaluation protocol and trusted-verifier boundary.
