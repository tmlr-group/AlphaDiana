# Last persisted attempt proof

Lean proves selection of the last matching attempt and unique first-seen key
order. The driver produces a comparison receipt for the generated sequences
against Diana's selector.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`check_latest_attempt.py`](check_latest_attempt.py) | Check the Lean proof and compare its reference with Diana's sample selector. |
| [`lakefile.toml`](lakefile.toml) | Lean project configuration for building the local proof reference. |
| [`LatestAttempt.lean`](LatestAttempt.lean) | Lean reference and proof declarations for the local executable specification. |
| [`lean-toolchain`](lean-toolchain) | Exact Lean toolchain selection used by the proof and comparison workflow. |

## Running and maintaining this scope

- Use the declared Lean toolchain and the local Python comparison driver.
- The proof establishes the reference property; comparison checks bind selected production behavior to that reference.
- Keep proof inputs and executable comparison cases aligned when changing latest-attempt selection.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Executable specifications and proofs](../README.md).
