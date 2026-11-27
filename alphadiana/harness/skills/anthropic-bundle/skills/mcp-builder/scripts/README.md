<!-- Diana repository directory guide -->

# MCP evaluation utilities

The scripts connect to the target server and evaluate tools using the supplied
evaluation format. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`connections.py`](connections.py) | Lightweight connection handling for MCP servers. |
| [`evaluation.py`](evaluation.py) | MCP Server Evaluation Harness This script evaluates MCP servers by running test questions against them using Claude. |
| [`example_evaluation.xml`](example_evaluation.xml) | Sample question/answer pairs in the XML input format consumed by evaluation.py. |
| [`requirements.txt`](requirements.txt) | Anthropic SDK and MCP Python dependencies for the evaluation harness. |

Parent guide: [MCP server building skill](../README.md).
