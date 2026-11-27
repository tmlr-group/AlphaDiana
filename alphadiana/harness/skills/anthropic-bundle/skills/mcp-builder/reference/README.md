<!-- Diana repository directory guide -->

# MCP development references

Reference material covers server implementation in Node and Python, tool
design and evaluation. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`evaluation.md`](evaluation.md) | This document provides guidance on creating comprehensive evaluations for MCP servers. |
| [`mcp_best_practices.md`](mcp_best_practices.md) | Follow these standardized naming patterns: |
| [`node_mcp_server.md`](node_mcp_server.md) | This document provides Node/TypeScript-specific best practices and examples for implementing MCP servers using the MCP TypeScript SDK. |
| [`python_mcp_server.md`](python_mcp_server.md) | This document provides Python-specific best practices and examples for implementing MCP servers using the MCP Python SDK. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [MCP server building skill](../README.md).
