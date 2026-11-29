# Robotics episode scoring

Robotics scorers read retained execution evidence and determine score validity.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native_episode.py`](native_episode.py) | Score completed native episodes with their benchmark-owned outcome semantics. |
| [`robotics.py`](robotics.py) | Apollo episode scoring: verify manifest-bound agent, direct-policy and replay outcomes; registers scorers independently of the harness registry. |

## Domain contract and usage

- `native_episode.py` validates retained episodes and official exclusions before interpreting native success.
- A missing or error episode must remain distinguishable from a completed scored failure.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.

## Verification

Use [the affected capability tests](../../../../../../tests/unit/benchmarks/test_native_episode.py).

Parent guide: [Diana namespace additions](../README.md).
