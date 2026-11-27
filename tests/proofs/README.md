# Executable specifications and proofs

Each child owns a proof reference, its tool configuration and a driver that
compares the reference with the production Python entry point.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`latest_attempt/`](latest_attempt/README.md) | Lean proves selection of the last matching attempt and unique first-seen key order. |

## Running and maintaining this scope

- Use the declared Lean toolchain and the local Python comparison driver.
- The proof establishes the reference property; comparison checks bind selected production behavior to that reference.
- Keep proof inputs and executable comparison cases aligned when changing latest-attempt selection.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
