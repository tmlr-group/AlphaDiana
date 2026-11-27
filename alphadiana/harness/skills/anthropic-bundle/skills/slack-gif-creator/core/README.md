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

Parent guide: [Slack GIF skill](../README.md).
