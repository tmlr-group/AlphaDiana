# AlgoTune task fixture catalog

The catalog contains a single toy task to exercise the loader's task
discovery.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`toy_speed/`](toy_speed/README.md) | The description and small Python task implementation provide the catalog test's local input. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [AlgoTune checkout fixture](../README.md).
