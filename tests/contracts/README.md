# Repository and public contracts

Check canonical module ownership, compatibility imports, repository
documentation and structural migration comparisons.

- [`test_release_documents.py`](test_release_documents.py) binds public links to archived bodies and excludes internal targets.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_release_documents.py`](test_release_documents.py) | Public Markdown links and headings validated against frozen archive contents and the selected export boundary. |
| [`test_repository_layout.py`](test_repository_layout.py) | Directory guides, config synchronization, installed resources, operator ownership, scoring/resume examples, and English repository text. |
| [`test_saved_run_migration.py`](test_saved_run_migration.py) | Strict comparison of saved business outcomes while ignoring irrelevant dictionary key ordering. |
| [`test_structure_owners.py`](test_structure_owners.py) | Canonical owners, removed namespaces, pickle identities, lazy imports, registry direction, retained Bio aliases, and shared review ownership. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/contracts` in the qualified development environment.
- Repository layout checks require the Git index; archive checks read archived Markdown bodies and selected targets rather than the current checkout.

Parent guide: [Test ownership](../README.md).
