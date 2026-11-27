# Horizon Math preparation fixture

The fixture supplies a small problem and baseline catalog plus the evaluation
script expected by the preparation code.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`catalog/`](catalog/README.md) | The problems and baselines JSON documents are local inputs for discovery and qualification tests. |
| [`scripts/`](scripts/README.md) | The small evaluate script supplies the evaluator entry point used by qualification fixtures. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Math catalog fixture trees](../README.md).
