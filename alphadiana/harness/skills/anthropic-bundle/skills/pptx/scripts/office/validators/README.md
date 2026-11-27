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

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Office package utilities](../README.md).
