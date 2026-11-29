# Pi runtime extensions

TypeScript assets connect task tools and emit baseline and audit events from a
running Pi process.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`mcp_tools.ts`](mcp_tools.ts) | Staged by `tool_session.py` into the subject input directory to expose admitted MCP tools to Pi. |
| [`pi_audit.ts`](pi_audit.ts) | Default audit extension selected by `harbor.py` for Pi/Harbor runs; emits audit evidence. |
| [`pi_baseline.ts`](pi_baseline.ts) | Default candidate extension selected by `harbor.py` for Pi/Harbor baseline runs. |

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.

Parent guide: [Pi adapter](../README.md).
