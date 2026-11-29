<!-- Diana repository directory guide -->

# PDF inspection and form utilities

The scripts inspect form fields and geometry, create validation overlays and
render pages to images. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`check_bounding_boxes.py`](check_bounding_boxes.py) | Read fields.json and report overlapping label/entry boxes or entry boxes shorter than their text. |
| [`check_fillable_fields.py`](check_fillable_fields.py) | Inspect a PDF with pypdf and print whether it contains fillable form fields. |
| [`convert_pdf_to_images.py`](convert_pdf_to_images.py) | Render PDF pages as page_N.png files in an existing output directory using pdf2image. |
| [`create_validation_image.py`](create_validation_image.py) | Draw entry boxes in red and label boxes in blue on a supplied page image. |
| [`extract_form_field_info.py`](extract_form_field_info.py) | Write fillable PDF field IDs, types, choices, page numbers, and rectangles to JSON. |
| [`extract_form_structure.py`](extract_form_structure.py) | Extract labels, horizontal lines, checkboxes, and geometry from a non-fillable PDF into JSON. |
| [`fill_fillable_fields.py`](fill_fillable_fields.py) | Validate field IDs and values, then populate AcroForm fields from JSON. |
| [`fill_pdf_form_with_annotations.py`](fill_pdf_form_with_annotations.py) | Add text annotations using field rectangles in image or PDF coordinates. |

Parent guide: [PDF skill](../README.md).
