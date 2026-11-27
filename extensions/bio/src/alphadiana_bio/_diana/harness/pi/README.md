# Pi Bio tool

[Single-cell tool server](single_cell_mcp.py) is the Bio-owned Pi entry point.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`single_cell_mcp.py`](single_cell_mcp.py) | Serve read-only analyses of one operator-supplied public H5AD over MCP. |

## Domain contract and usage

- The MCP tool provides read-only single-cell analyses over one operator-supplied public H5AD.
- It does not expose protected labels. Keep supplied-public-data admission separate from benchmark scoring.

## Verification

Use [the affected capability tests](../../../../../../../tests/integration/test_pi_mcp_tools.py).

Parent guide: [Bio agent providers](../README.md).
