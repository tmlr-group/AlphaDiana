# Pi Bio tool

[Single-cell tool server](single_cell_mcp.py) is the Bio-owned Pi entry point.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`single_cell_mcp.py`](single_cell_mcp.py) | Serve read-only analyses of one operator-supplied public H5AD over MCP. |

## Domain contract and usage

- The MCP tool provides read-only single-cell analyses over one operator-supplied public H5AD.
- It does not expose protected labels. Keep supplied-public-data admission separate from benchmark scoring.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio agent providers](../README.md).
