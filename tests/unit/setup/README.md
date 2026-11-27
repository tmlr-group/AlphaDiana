# Setup utility tests

Check the operator setup security guard's decisions on fixture inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_security_guard.py`](test_security_guard.py) | 2 test functions covering english preflight alert preserves startup decision; translated slave alert still triggers recovery command. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/setup` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
