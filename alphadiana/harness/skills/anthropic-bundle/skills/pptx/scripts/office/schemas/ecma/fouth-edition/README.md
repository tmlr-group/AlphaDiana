<!-- Diana repository directory guide -->

# ECMA Open Packaging Conventions

The PowerPoint skill uses this directory. XSDs cover package content types,
core properties, digital signatures and relationships. The directory name
follows the upstream layout. This is part of the vendored Anthropic skill
bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`opc-contentTypes.xsd`](opc-contentTypes.xsd) | XML Schema validation rules for opc contentTypes. |
| [`opc-coreProperties.xsd`](opc-coreProperties.xsd) | XML Schema validation rules for opc coreProperties. |
| [`opc-digSig.xsd`](opc-digSig.xsd) | XML Schema validation rules for opc digSig. |
| [`opc-relationships.xsd`](opc-relationships.xsd) | XML Schema validation rules for opc relationships. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [ECMA packaging schemas](../README.md).
