<!-- Diana repository directory guide -->

# ISO Office Open XML schemas

The PowerPoint skill uses this directory. The XSDs define WordprocessingML,
SpreadsheetML, PresentationML and related drawing formats for document
validation. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`dml-chart.xsd`](dml-chart.xsd) | XML Schema validation rules for dml chart. |
| [`dml-chartDrawing.xsd`](dml-chartDrawing.xsd) | XML Schema validation rules for dml chartDrawing. |
| [`dml-diagram.xsd`](dml-diagram.xsd) | XML Schema validation rules for dml diagram. |
| [`dml-lockedCanvas.xsd`](dml-lockedCanvas.xsd) | XML Schema validation rules for dml lockedCanvas. |
| [`dml-main.xsd`](dml-main.xsd) | XML Schema validation rules for dml main. |
| [`dml-picture.xsd`](dml-picture.xsd) | XML Schema validation rules for dml picture. |
| [`dml-spreadsheetDrawing.xsd`](dml-spreadsheetDrawing.xsd) | XML Schema validation rules for dml spreadsheetDrawing. |
| [`dml-wordprocessingDrawing.xsd`](dml-wordprocessingDrawing.xsd) | XML Schema validation rules for dml wordprocessingDrawing. |
| [`pml.xsd`](pml.xsd) | XML Schema validation rules for pml. |
| [`shared-additionalCharacteristics.xsd`](shared-additionalCharacteristics.xsd) | XML Schema validation rules for shared additionalCharacteristics. |
| [`shared-bibliography.xsd`](shared-bibliography.xsd) | XML Schema validation rules for shared bibliography. |
| [`shared-commonSimpleTypes.xsd`](shared-commonSimpleTypes.xsd) | XML Schema validation rules for shared commonSimpleTypes. |
| [`shared-customXmlDataProperties.xsd`](shared-customXmlDataProperties.xsd) | XML Schema validation rules for shared customXmlDataProperties. |
| [`shared-customXmlSchemaProperties.xsd`](shared-customXmlSchemaProperties.xsd) | XML Schema validation rules for shared customXmlSchemaProperties. |
| [`shared-documentPropertiesCustom.xsd`](shared-documentPropertiesCustom.xsd) | XML Schema validation rules for shared documentPropertiesCustom. |
| [`shared-documentPropertiesExtended.xsd`](shared-documentPropertiesExtended.xsd) | XML Schema validation rules for shared documentPropertiesExtended. |
| [`shared-documentPropertiesVariantTypes.xsd`](shared-documentPropertiesVariantTypes.xsd) | XML Schema validation rules for shared documentPropertiesVariantTypes. |
| [`shared-math.xsd`](shared-math.xsd) | XML Schema validation rules for shared math. |
| [`shared-relationshipReference.xsd`](shared-relationshipReference.xsd) | XML Schema validation rules for shared relationshipReference. |
| [`sml.xsd`](sml.xsd) | XML Schema validation rules for sml. |
| [`vml-main.xsd`](vml-main.xsd) | XML Schema validation rules for vml main. |
| [`vml-officeDrawing.xsd`](vml-officeDrawing.xsd) | XML Schema validation rules for vml officeDrawing. |
| [`vml-presentationDrawing.xsd`](vml-presentationDrawing.xsd) | XML Schema validation rules for vml presentationDrawing. |
| [`vml-spreadsheetDrawing.xsd`](vml-spreadsheetDrawing.xsd) | XML Schema validation rules for vml spreadsheetDrawing. |
| [`vml-wordprocessingDrawing.xsd`](vml-wordprocessingDrawing.xsd) | XML Schema validation rules for vml wordprocessingDrawing. |
| [`wml.xsd`](wml.xsd) | XML Schema validation rules for wml. |
| [`xml.xsd`](xml.xsd) | XML Schema validation rules for xml. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Office XML schema families](../README.md).
