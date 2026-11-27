# Robotics episode scoring

[Native episode scorer](native_episode.py) reads retained execution evidence and determines score validity.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native_episode.py`](native_episode.py) | Score completed native episodes with their benchmark-owned outcome semantics. |

## Domain contract and usage

- `native_episode.py` validates retained episodes and official exclusions before interpreting native success.
- A missing or error episode must remain distinguishable from a completed scored failure.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
