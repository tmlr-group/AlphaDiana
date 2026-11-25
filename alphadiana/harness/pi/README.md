# Pi adapter

[`agent.py`](agent.py) runs native Pi. [`tool_session.py`](tool_session.py)
handles tool sessions, and [`assets/`](assets/) and [`deploy/`](deploy/) hold
resources used by the adapter.

## Terminal-Bench 2 in Harbor

[`harbor.py`](harbor.py) implements the Diana agent
`terminal_bench2_pi_harbor`. It submits the trial to Harbor, which manages the
disposable task container and runs the official verifier.
[`harbor_trial_support.py`](harbor_trial_support.py) handles live trial
configuration, diagnostics, and artifact collection.

[`harbor_adapter.py`](harbor_adapter.py) is the installed-agent entry point
loaded by Harbor to launch Pi in the task container. It imports the optional
Harbor package when Harbor loads the adapter. See the
[Pi Harbor integration guide](../../../docs/harnesses/pi-harbor.md).

## Reading saved trials

[`harbor_evidence.py`](harbor_evidence.py) validates the retained artifact
hashes, trial and task identities, and recorded prompt before projecting native
Pi events. It reads saved artifacts without starting Pi or Harbor.
