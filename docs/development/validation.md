# Structural validation

Use the approved Python 3.10 and 3.13 environments without changing their
installed dependencies. Run from the checkout for source tests:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q -p no:cacheprovider tests
python -m pytest --collect-only -q tests
ruff check alphadiana tests install scripts
```

Record the actual command, source SHA, environment inventory, JUnit results,
external prerequisites and any existing lint baseline. Compare node IDs through
the explicit old/new test-file mapping; a renamed path is not a removed test.
Focused structural gates are `tests/contracts`, the harness capture/native
ownership tests under `tests/unit/harness`, and the integration layer/installer
contracts. Installer artifact tests require `ALPHA_ARTIFACT_TEST_BUNDLE` pointing
to the approved bundle; they must not silently fetch a different combination.

Build a wheel from the frozen source and install it non-editable into a fresh
environment with the approved Core artifact. Outside the checkout, validate
canonical installed provenance, public aliases, packaged native bridge/prompt
resources, the deterministic example and applicable contract suites. Installed
checks must not inject a source checkout or sibling `PYTHONPATH`.

Historical server evidence remains bound to its original source and wheel hashes.
This structural change requires new Mac qualification. Deferred GPU/container,
ordinary Pi, Hebe numeric, training and Codex profiles are not executed or claimed
by these checks; their issues retain the explicit owner decisions.
