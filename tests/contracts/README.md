# Repository and public contracts

Check canonical module ownership, compatibility imports, repository
documentation and structural migration comparisons.

- [`test_release_documents.py`](test_release_documents.py) binds public links to archived bodies and excludes internal targets.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_release_documents.py`](test_release_documents.py) | 2 test functions covering links use the archived body and heading; public links cannot depend on excluded files. |
| [`test_repository_layout.py`](test_repository_layout.py) | 7 test functions covering tracked directories have guides; historical experiment configs are synchronized. |
| [`test_saved_run_migration.py`](test_saved_run_migration.py) | 2 test functions covering same score does not hide a changed outcome; matching records keep dictionary key order irrelevant. |
| [`test_structure_owners.py`](test_structure_owners.py) | 14 test functions covering removed namespace fails explicitly; canonical module does not register legacy alias. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/contracts` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- Repository layout checks require the Git index; archive checks read archived Markdown bodies and selected targets rather than the current checkout.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
