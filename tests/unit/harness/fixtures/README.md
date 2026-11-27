# Capture compatibility fixture

The saved legacy capture pickle record is used to check historical record
decoding and class ownership.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`capture_legacy_pickle.json`](capture_legacy_pickle.json) | JSON resource with `source_revision`, `source_sha256`, `pickle_sha256`, `pickle_base64` fields. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Harness runtime tests](../README.md).
