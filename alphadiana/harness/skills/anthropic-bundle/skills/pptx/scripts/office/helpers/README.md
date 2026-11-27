<!-- Diana repository directory guide -->

# Office XML edit helpers

These DOCX helpers merge adjacent text runs and simplify tracked changes.
They remain in the shared Office layout; `unpack.py` calls them only for DOCX inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`merge_runs.py`](merge_runs.py) | Merge adjacent runs with identical formatting in DOCX. |
| [`simplify_redlines.py`](simplify_redlines.py) | Simplify tracked changes by merging adjacent w:ins or w:del elements. |

Parent guide: [Office package utilities](../README.md).
