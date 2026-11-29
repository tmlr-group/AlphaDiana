# Acceptance configurations

The API profiles define bounded qualification cases for the supported
benchmark and provider interface.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`api/`](api/README.md) | These 28 explicit configurations cover five reasoning benchmarks on four harnesses, SWE-bench Verified Mini on four harnesses, and Terminal-Bench 2 on four harnesses. |

## Qualification scope

- Use `api/manifest.json` to select the public-API cells and `api/fixtures.json` to bind their semantic task identities.
- These recipes qualify functional entry points and retained evidence. They do not define a model performance comparison.
- Follow the API matrix driver prerequisites before running cells that launch native agents or protected evaluators.

Parent guide: [Configuration map](../README.md).
