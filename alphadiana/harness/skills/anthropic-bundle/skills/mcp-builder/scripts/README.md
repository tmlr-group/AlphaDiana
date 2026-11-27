<!-- Diana repository directory guide -->

# MCP evaluation utilities

The scripts connect to the target server and evaluate tools using the supplied
evaluation format. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`connections.py`](connections.py) | Lightweight connection handling for MCP servers. |
| [`evaluation.py`](evaluation.py) | MCP Server Evaluation Harness This script evaluates MCP servers by running test questions against them using Claude. |
| [`example_evaluation.xml`](example_evaluation.xml) | Runtime or build resource for example evaluation; consumed by the adjacent implementation. |
| [`requirements.txt`](requirements.txt) | Text resource: requirements. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [MCP server building skill](../README.md).
