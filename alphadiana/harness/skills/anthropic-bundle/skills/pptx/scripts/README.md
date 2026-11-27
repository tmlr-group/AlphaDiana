<!-- Diana repository directory guide -->

# PowerPoint utilities

The utilities create slides and thumbnails and clean presentation files. The
Office package helpers live in the child directory. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`office/`](office/README.md) | The PowerPoint skill uses this directory. |
| [`add_slide.py`](add_slide.py) | Add a new slide to an unpacked PPTX directory. |
| [`clean.py`](clean.py) | Remove unreferenced files from an unpacked PPTX directory. |
| [`thumbnail.py`](thumbnail.py) | Create thumbnail grids from PowerPoint presentation slides. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [PowerPoint skill](../README.md).
