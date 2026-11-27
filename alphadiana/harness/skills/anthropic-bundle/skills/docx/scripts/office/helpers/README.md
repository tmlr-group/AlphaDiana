<!-- Diana repository directory guide -->

# Office XML edit helpers

The Word skill uses this directory. These tools merge adjacent runs and
simplify redlines during package editing. This is part of the vendored
Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`merge_runs.py`](merge_runs.py) | Merge adjacent runs with identical formatting in DOCX. |
| [`simplify_redlines.py`](simplify_redlines.py) | Simplify tracked changes by merging adjacent w:ins or w:del elements. |

Parent guide: [Office package utilities](../README.md).
