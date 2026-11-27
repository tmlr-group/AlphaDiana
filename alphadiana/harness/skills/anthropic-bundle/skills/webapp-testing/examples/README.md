<!-- Diana repository directory guide -->

# Browser test examples

Examples show console capture, element discovery and interaction with a local
HTML page. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`console_logging.py`](console_logging.py) | Module declarations and shared values for console logging. |
| [`element_discovery.py`](element_discovery.py) | Module declarations and shared values for element discovery. |
| [`static_html_automation.py`](static_html_automation.py) | Module declarations and shared values for static html automation. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Web application testing skill](../README.md).
