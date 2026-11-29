<!-- Diana repository directory guide -->

# Skill evaluation viewer

The generator assembles evaluation results into the HTML viewer for review.
This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`generate_review.py`](generate_review.py) | Generate and serve a review page for eval results. |
| [`viewer.html`](viewer.html) | HTML template loaded by generate_review.py to present evaluation outputs and collect feedback. |

Parent guide: [Skill creation skill](../README.md).
