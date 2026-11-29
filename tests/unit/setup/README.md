# Setup utility tests

Check the operator setup security guard's decisions on fixture inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_security_guard.py`](test_security_guard.py) | Checks english preflight alert preserves startup decision; translated slave alert still triggers recovery command. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/setup` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
