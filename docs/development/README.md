# Development and verification guide

Use the [structure preferences](structure.md) when placing code or documentation.
The [validation guide](validation.md) maps supported entry points to repeatable
source and wheel checks.

[Release document selection](release-documents.md) defines public source, navigation,
sdist and wheel boundaries, migration owners and artifact inspection commands.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`release-documents.md`](release-documents.md) | Public-source, documentation, sdist, and wheel selection plus artifact audit procedure. |
| [`structure.md`](structure.md) | Code ownership, directory boundaries, compatibility paths, and resource placement rules. |
| [`validation.md`](validation.md) | Source, installed-artifact, runtime, and release validation commands and evidence requirements. |

## Reading and maintaining this section

- Use structure for ownership, validation for executed evidence, and release-documents for public artifact selection.
- Prose changes need whitespace, local-link, and accuracy checks. Runtime/package changes require the affected contracts and installed consumers.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](release-documents.md); navigation alone does not define package contents.

Parent guide: [AlphaDiana documentation](../README.md).
