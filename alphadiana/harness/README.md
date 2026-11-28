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

- [`sandboxes/`](sandboxes/) manages evaluation sessions, including
  Podman environments and the runner's sandbox pool. Core supplies reusable
  process, workspace, and container operations.
- [`capture/`](capture/) records model, policy, sampling, and token evidence
  emitted during native runs. `harness.capture` exposes the versioned reader
  and its historic record classes.
- [`native_program/`](native_program/) owns the candidate-only evaluation
  protocol and the trusted verifier boundary.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_native/`](_native/README.md) | The native path admits configuration, invokes processes or containers and retains evidence. |
| [`apollo/`](apollo/README.md) | Use the `apollo` agent to evaluate a solver through AlphaApollo's versioned public execution API. |
| [`capture/`](capture/README.md) | Public record types, capture production, endpoint handling and legacy batch conversion form the evidence boundary used by training consumers. |
| [`container_patch/`](container_patch/README.md) | The historical `alphadiana.harness.container_patch.agent` module resolves to the SWE-bench Docker agent. |
| [`deepseek_harness/`](deepseek_harness/README.md) | Run the DeepSeek harness and convert its rollout output into the common agent or training capture contract. |
| [`direct_llm/`](direct_llm/README.md) | The agent sends model requests and returns answers, timing and captured usage. |
| [`sandboxes/`](sandboxes/README.md) | `base.py` defines the sandbox and task session contracts. |
| [`native_program/`](native_program/README.md) | `alphadiana.harness.native_program` is the public import surface for `NativeProgramConfig`, `NativePythonRunner`, `NativeRuntimeError`, and `cleanup_native_processes`. |
| [`openclaw/`](openclaw/README.md) | Configure the gateway and runtime, submit a task and capture the response, terminal output and trace. |
| [`opencode/`](opencode/README.md) | Prepare the OpenCode runtime and request settings, run a task and retain outputs and usage. |
| [`pi/`](pi/README.md) | `agent.py` runs native Pi. |
| [`proxies/`](proxies/README.md) | Proxy code captures usage and log probabilities, mediates the advertised tool surface and preserves request evidence across harnesses. |
| [`skills/`](skills/README.md) | Skill bundles consumed by `agent.config.skill_folder` in benchmark configs. |
| [`swebench_docker/`](swebench_docker/README.md) | `agent.py` registers `swebench_docker`. |
| [`terminus2/`](terminus2/README.md) | Submit terminal tasks and translate the job's saved results into the common evaluation response. |
| [`zeroclaw/`](zeroclaw/README.md) | Configure the runtime, invoke the agent and capture terminal output and traces. |
| [`attachments.py`](attachments.py) | Utilities for benchmark task attachments. |
| [`base.py`](base.py) | Agent base class and AgentResponse dataclass. |
| [`native.py`](native.py) | Versioned public operations for Diana-owned native harness runtimes. |
| [`registry.py`](registry.py) | Agent registrations owned by this capability; no workflow imports. |
| [`settings.py`](settings.py) | Subject configuration primitives, independent of workflow composition. |
| [`studio.py`](studio.py) | A frozen Studio asset consumer over Core generation and the existing Runner. |
| [`studio_generation.py`](studio_generation.py) | Admit a frozen native generation before constructing Core's provider client. |
| [`sweagent.py`](sweagent.py) | Optional upstream SWE-agent adapter; native control loop stays upstream. |
| [`sweagent_evidence.py`](sweagent_evidence.py) | Read retained SWE-agent control exits without counting them as model turns. |

## Invocation and evidence flow

- Compose agents through the public API or configuration registry. Each adapter owns its upstream invocation and evidence projection.
- Reuse Core mechanisms for processes, containers, and workspaces. Diana owns benchmark-specific policy, capture, and lifecycle decisions.
- Keep container/process cleanup with the runtime owner and keep trusted evaluator material outside subject inputs.

## Verification

Use [tests for this capability](../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Package ownership](../README.md).

## Shared response projection

[response_evidence.py](response_evidence.py) projects retained runtime events into
agent response trajectories. It performs no network proxying. File aliases are
shared result metadata owned by [artifact_manifest.py](../results/artifact_manifest.py).

The robotics companion adds [Apollo episode harnesses](../../extensions/robotics/src/alphadiana_robotics/_diana/harness/apollo/robotics/README.md).
