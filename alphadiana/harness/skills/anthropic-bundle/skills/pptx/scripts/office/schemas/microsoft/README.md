<!-- Diana repository directory guide -->

# Microsoft Office schema extensions

The PowerPoint skill uses this directory. The XSDs define Microsoft Word
markup extensions from multiple released versions. This is part of the
vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`wml-2010.xsd`](wml-2010.xsd) | XML Schema validation rules for wml 2010. |
| [`wml-2012.xsd`](wml-2012.xsd) | XML Schema validation rules for wml 2012. |
| [`wml-2018.xsd`](wml-2018.xsd) | XML Schema validation rules for wml 2018. |
| [`wml-cex-2018.xsd`](wml-cex-2018.xsd) | XML Schema validation rules for wml cex 2018. |
| [`wml-cid-2016.xsd`](wml-cid-2016.xsd) | XML Schema validation rules for wml cid 2016. |
| [`wml-sdtdatahash-2020.xsd`](wml-sdtdatahash-2020.xsd) | XML Schema validation rules for wml sdtdatahash 2020. |
| [`wml-symex-2015.xsd`](wml-symex-2015.xsd) | XML Schema validation rules for wml symex 2015. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Office XML schema families](../README.md).
