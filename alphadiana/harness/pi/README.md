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

[`results/harbor.py`](../../results/harbor.py) validates the retained artifact
hashes, trial and task identities, and recorded prompt before projecting native
Pi events. It reads saved artifacts without starting Pi or Harbor.
