<!-- Diana repository directory guide -->

# Spreadsheet utilities

The recalculation command updates workbook formulas and checks output. The
Office directory supplies package tools. This is part of the vendored
Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`office/`](office/README.md) | The Excel skill uses this directory. |
| [`recalc.py`](recalc.py) | Excel Formula Recalculation Script Recalculates all formulas in an Excel file using LibreOffice |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Spreadsheet skill](../README.md).
