# Harness ownership

## Agent contract and shared code

- [`base.py`](base.py) defines the agent interface and response type.
  [`registry.py`](registry.py) registers implementations by configuration name.
- [`native.py`](native.py) is the supported API for native harnesses.
  [`_native/`](_native/) owns configuration, invocation, process and container
  transport, and the deployable bridge.
- [`attachments.py`](attachments.py) prepares binary attachments for OpenClaw
  and OpenCode. [`settings.py`](settings.py) resolves shared agent settings.
- [`studio_generation.py`](studio_generation.py) supplies generation, budget,
  and admission logic to [Studio](studio.py) and
  [Research services](../services/research/).

## Agent implementations

[Direct LLM](direct_llm/), [Apollo](apollo/), [DeepSeek](deepseek_harness/),
[OpenClaw](openclaw/), [OpenCode](opencode/), [Pi](pi/),
[Studio](studio.py), [SWE-agent](sweagent.py), [Terminus 2](terminus2/),
and [ZeroClaw](zeroclaw/) own their runtime adapters. Apollo supports its
historical import and serialization names through a compatibility path.

[`swebench_docker/`](swebench_docker/) owns the `swebench_docker` agent.
It runs patch-generation agents in a task container and keeps their launchers
with the adapter.

## Sessions and evidence

- [`environments/`](environments/) manages evaluation sessions, including
  Podman environments and the runner's sandbox pool. Core supplies reusable
  process, workspace, and container operations.
- [`capture/`](capture/) records model, policy, sampling, and token evidence
  emitted during native runs. `harness.capture` exposes the versioned reader
  and its historic record classes.
- [`native_program/`](native_program/) owns the candidate-only evaluation
  protocol and the trusted verifier boundary.
