# Native ZeroClaw trace fixture

Captured from ZeroClaw 0.6.9 with Qwen/Qwen3.5-27B on 2026-09-28 UTC. Prompt: use the shell tool to calculate 173 multiplied by 29 with Python, then report the result. Two actual provider calls and one native shell call. This is a constructed diagnostic task executed on the real runtime, not a benchmark acceptance result. Native event bytes are retained without edits; localhost URLs are ephemeral proxy addresses and contain no credentials.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native-0.6.9-tool-trace.jsonl`](native-0.6.9-tool-trace.jsonl) | Native tool trace consumed by `test_zeroclaw_trace.py` and offline workflow-analysis tests to check calls, rounds, and usage. |

Parent guide: [Shared test records](../README.md).
