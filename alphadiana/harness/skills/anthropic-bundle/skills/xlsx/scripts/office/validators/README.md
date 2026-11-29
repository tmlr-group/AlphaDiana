<!-- Diana repository directory guide -->

# Office package validators

These validators check DOCX and PPTX markup, package relationships, and Word
tracked changes. They do not validate XLSX workbooks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`base.py`](base.py) | Base validator with common validation logic for document files. |
| [`docx.py`](docx.py) | Validator for Word document XML files against XSD schemas. |
| [`pptx.py`](pptx.py) | Validator for PowerPoint presentation XML files against XSD schemas. |
| [`redlining.py`](redlining.py) | Validator for tracked changes in Word documents. |

Parent guide: [Office package utilities](../README.md).
