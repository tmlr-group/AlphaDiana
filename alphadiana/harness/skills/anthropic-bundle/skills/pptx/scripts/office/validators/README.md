<!-- Diana repository directory guide -->

# Office package validators

The PowerPoint skill uses this directory. The validators check package
relationships, document markup and tracked changes using the bundled schemas.
This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`base.py`](base.py) | Base validator with common validation logic for document files. |
| [`docx.py`](docx.py) | Validator for Word document XML files against XSD schemas. |
| [`pptx.py`](pptx.py) | Validator for PowerPoint presentation XML files against XSD schemas. |
| [`redlining.py`](redlining.py) | Validator for tracked changes in Word documents. |

Parent guide: [Office package utilities](../README.md).
