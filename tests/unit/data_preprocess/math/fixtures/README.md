# Math catalog fixture trees

These miniature AlgoTune and Horizon Math directories reproduce the input
layouts used by catalog tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`algotune/`](algotune/README.md) | Mirror the upstream catalog folder so the prepare code can discover and load a local example task. |
| [`horizon_math/`](horizon_math/README.md) | The fixture supplies a small problem and baseline catalog plus the evaluation script expected by the preparation code. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Math preparation tests](../README.md).
