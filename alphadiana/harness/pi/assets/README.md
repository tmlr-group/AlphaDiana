# Pi runtime extensions

TypeScript assets connect task tools and emit baseline and audit events from a
running Pi process.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`mcp_tools.ts`](mcp_tools.ts) | Source for mcp tools; invoked by the adjacent runtime or build recipe. |
| [`pi_audit.ts`](pi_audit.ts) | Source for pi audit; invoked by the adjacent runtime or build recipe. |
| [`pi_baseline.ts`](pi_baseline.ts) | Source for pi baseline; invoked by the adjacent runtime or build recipe. |

## Adapter contract and prerequisites

- The parent adapter selects these build, launcher, bridge, or runtime assets. Use the parent README before invoking an asset directly.
- Keep source pins, dependency locks, and resource paths aligned with the adapter consumer and package-data selection.
- Container builds and launchers have real process/network effects. Use only the profile and runtime admitted for the intended evaluation.

## Verification

Use [tests for this capability](../../../../tests/unit/harness/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Pi adapter](../README.md).
