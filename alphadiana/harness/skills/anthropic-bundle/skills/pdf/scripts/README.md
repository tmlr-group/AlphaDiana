<!-- Diana repository directory guide -->

# PDF inspection and form utilities

The scripts inspect form fields and geometry, create validation overlays and
render pages to images. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`check_bounding_boxes.py`](check_bounding_boxes.py) | Defines `RectAndField`, `get_bounding_box_messages`. |
| [`check_fillable_fields.py`](check_fillable_fields.py) | Module declarations and shared values for check fillable fields. |
| [`convert_pdf_to_images.py`](convert_pdf_to_images.py) | Defines `convert`. |
| [`create_validation_image.py`](create_validation_image.py) | Defines `create_validation_image`. |
| [`extract_form_field_info.py`](extract_form_field_info.py) | Defines `get_full_annotation_field_id`, `make_field_dict`, `get_field_info`, `write_field_info`. |
| [`extract_form_structure.py`](extract_form_structure.py) | Extract form structure from a non-fillable PDF. |
| [`fill_fillable_fields.py`](fill_fillable_fields.py) | Defines `fill_pdf_fields`, `validation_error_for_field_value`, `monkeypatch_pydpf_method`. |
| [`fill_pdf_form_with_annotations.py`](fill_pdf_form_with_annotations.py) | Defines `transform_from_image_coords`, `transform_from_pdf_coords`, `fill_pdf_form`. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [PDF skill](../README.md).
