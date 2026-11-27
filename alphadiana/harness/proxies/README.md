# Harness request and evidence adapters

Proxy code captures usage and log probabilities, mediates the advertised tool
surface and preserves request evidence across harnesses.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`harness_strip.py`](harness_strip.py) | Per-harness section-aware system-prompt strip for the no_tools micro cell. |
| [`logprob_capture.py`](logprob_capture.py) | Resolve capture settings and normalize OpenAI token probabilities into retained request records. |
| [`logprob_proxy.py`](logprob_proxy.py) | OpenAI-compatible proxy that injects and captures chat-completion logprobs. |
| [`native_capture.py`](native_capture.py) | Optional provider observation around an upstream-owned subprocess. |
| [`openclaw.py`](openclaw.py) | OpenClaw gateway wire compatibility: rename reasoning and strip captured SSE logprobs. |
| [`preservation.py`](preservation.py) | Helpers for normalizing preserved runtime artifacts into AgentResponse fields. |
| [`tool_filter_proxy.py`](tool_filter_proxy.py) | Tool-stripping HTTP proxy with optional system-prompt patching. |

## Proxy consumers and evidence

- Harness adapters call these request, filtering, capture, and preservation helpers. They are not separately registered agents.
- `tool_filter_proxy.py` enforces the advertised tool surface; `harness_strip.py` applies the declared prompt intervention.
- Keep native runtime ownership with the calling adapter. Captured requests, probabilities, and usage retain their original provenance and absence states.

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Harness ownership](../README.md).
