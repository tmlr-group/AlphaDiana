# Mini-SWE-agent adapter

This directory owns the mini_swe_agent registry adapter for native mini-SWE-agent 2.4.6 execution against a single SWE-bench instance.

agent.py validates runtime settings, writes the native configuration and prompt, invokes mini-extra, and projects the retained trajectory and provider-reported usage into AgentResponse. __init__.py exposes the package. The executable, task dataset, container runtime and verifier remain deployment prerequisites; mocked contract checks do not qualify a real native run.
