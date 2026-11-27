<!-- Diana repository directory guide -->

# PowerPoint utilities

The utilities create slides and thumbnails and clean presentation files. The
Office package helpers live in the child directory. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`office/`](office/README.md) | The PowerPoint skill uses this directory. |
| [`add_slide.py`](add_slide.py) | Duplicate a slide or create one from a layout in an unpacked PPTX; print its presentation.xml slide-ID entry. |
| [`clean.py`](clean.py) | Delete unreferenced slides, relationships, resources, and content-type entries from an unpacked PPTX. |
| [`thumbnail.py`](thumbnail.py) | Create labelled JPEG thumbnail grids from PPTX slides using LibreOffice and pdftoppm. |

Parent guide: [PowerPoint skill](../README.md).
