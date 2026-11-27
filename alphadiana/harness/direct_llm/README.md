# Direct model adapter

The agent sends model requests and returns answers, timing and captured usage.
The terminal adapter handles command-oriented tasks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent.py`](agent.py) | Direct LLM baseline - single-turn prompting without an agent framework. |
| [`terminal.py`](terminal.py) | TerminalBench-2 DirectLLM agent with a shared control-side harness. |

## Verification

Use [tests for this capability](../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Harness ownership](../README.md).
