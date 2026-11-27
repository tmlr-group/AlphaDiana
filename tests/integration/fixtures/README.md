# Frozen integration inputs

The frozen Issue 139 result records supply historical inputs for migration and
saved-output checks.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`issue139_frozen_results.json`](issue139_frozen_results.json) | JSON resource with `source_revision`, `source_files`, `cases` fields. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Cross-component tests](../README.md).
