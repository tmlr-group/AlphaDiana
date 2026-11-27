# Capture compatibility fixture

The saved legacy capture pickle record is used to check historical record
decoding and class ownership.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`capture_legacy_pickle.json`](capture_legacy_pickle.json) | Encoded historical capture object and provenance hashes consumed by `test_capture_ownership.py` to check unpickling and canonical class ownership. |

Parent guide: [Harness runtime tests](../README.md).
