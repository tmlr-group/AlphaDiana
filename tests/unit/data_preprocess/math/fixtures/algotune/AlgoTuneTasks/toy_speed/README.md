# AlgoTune toy task

The description and small Python task implementation provide the catalog
test's local input.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`description.txt`](description.txt) | Text resource: description. |
| [`toy_speed.py`](toy_speed.py) | Module declarations and shared values for toy speed. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [AlgoTune task fixture catalog](../README.md).
