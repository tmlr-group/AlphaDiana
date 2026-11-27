# Auditor test fixtures

[delete_probe.cc](delete_probe.cc) checks key deletion and read behavior in
the controlled CPU smoke test in [test_cpu_fixture.py](../test_cpu_fixture.py).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`delete_probe.cc`](delete_probe.cc) | Source for delete probe; invoked by the adjacent runtime or build recipe. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Auditor tests](../README.md).
