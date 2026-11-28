# Pi adapter

[`agent.py`](agent.py) runs native Pi. [`tool_session.py`](tool_session.py)
handles tool sessions, and [`assets/`](assets/) and [`deploy/`](deploy/) hold
resources used by the adapter.

## Terminal-Bench 2 in Harbor

[`harbor.py`](harbor.py) implements the Diana agent
`terminal_bench2_pi_harbor`. It submits the trial to Harbor, which manages the
disposable task container and runs the official verifier. The same module
validates configuration, collects trial artifacts, and provides the installed
agent that Harbor loads to launch Pi. Accessing the installed agent loads the
optional Harbor package. The [published import paths](_legacy/README.md)
resolve to this implementation. See the
[Pi Harbor integration guide](../../../docs/harnesses/pi-harbor.md).

## Reading saved trials

[`harbor_evidence.py`](harbor_evidence.py) validates the retained artifact
hashes, trial and task identities, and recorded prompt before projecting native
Pi events. It reads saved artifacts without starting Pi or Harbor.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_legacy/`](_legacy/README.md) | `alphadiana.harness.pi.harbor_adapter` and `alphadiana.harness.pi.harbor_results` resolve to the current Pi Harbor implementation. |
| [`assets/`](assets/README.md) | TypeScript assets connect task tools and emit baseline and audit events from a running Pi process. |
| [`deploy/`](deploy/README.md) | The Compose definition describes the Pi deployment services and their runtime configuration. |
| [`agent.py`](agent.py) | Pi JSON CLI in a disposable Podman task container. |
| [`harbor.py`](harbor.py) | AlphaDiana harness that delegates Pi + Terminal-Bench execution to Harbor. |
| [`harbor_evidence.py`](harbor_evidence.py) | Read retained Pi Harbor artifacts, validate identities and project native events offline. |
| [`tool_session.py`](tool_session.py) | One task's owned MCP process, explicit grants, bounded calls and Pi endpoint. |
| [`version.py`](version.py) | The Pi version Diana pins, and the version a host-process Pi actually runs. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
