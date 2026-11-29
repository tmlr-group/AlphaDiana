<!-- Diana repository directory guide -->

# Browser test examples

Examples show console capture, element discovery and interaction with a local
HTML page. This is part of the vendored Anthropic skill bundle.

These scripts require Playwright and its Chromium browser. Update hard-coded
URLs, selectors, HTML paths, and output paths before running them.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`console_logging.py`](console_logging.py) | Open localhost:5173, capture console messages, click Dashboard, and write console.log. |
| [`element_discovery.py`](element_discovery.py) | Inspect buttons, links, and input fields at localhost:5173; save /tmp/page_discovery.png. |
| [`static_html_automation.py`](static_html_automation.py) | Open a local HTML file, fill and submit its sample form, and save before/after screenshots. |

Parent guide: [Web application testing skill](../README.md).
