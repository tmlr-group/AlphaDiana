<!-- Diana repository directory guide -->

# GIF rendering utilities

Frame composition, timing helpers and validation support the GIF builder. This
is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`easing.py`](easing.py) | Easing Functions - Timing functions for smooth animations. |
| [`frame_composer.py`](frame_composer.py) | Frame Composer - Utilities for composing visual elements into frames. |
| [`gif_builder.py`](gif_builder.py) | GIF Builder - Core module for assembling frames into GIFs optimized for Slack. |
| [`validators.py`](validators.py) | Validators - Check if GIFs meet Slack's requirements. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Slack GIF skill](../README.md).
