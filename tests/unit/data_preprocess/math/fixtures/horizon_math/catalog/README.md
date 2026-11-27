# Horizon Math test catalog

The problems and baselines JSON documents are local inputs for discovery and
qualification tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`baselines.json`](baselines.json) | JSON array used by the adjacent owner. |
| [`problems_full.json`](problems_full.json) | JSON array used by the adjacent owner. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Horizon Math preparation fixture](../README.md).
