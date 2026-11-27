<!-- Diana repository directory guide -->

# Local server test helper

The server helper owns setup and cleanup around a browser test command. This
is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`with_server.py`](with_server.py) | Start one or more servers, wait for them to be ready, run a command, then clean up. |

Parent guide: [Web application testing skill](../README.md).
