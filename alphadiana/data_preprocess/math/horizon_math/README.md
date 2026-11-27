# Horizon Math qualification

[`qualification.json`](qualification.json) contains the reviewed status,
disposition, notes, original public problem source and verifier path for all
136 tasks. The indices are zero-based positions in the pinned upstream
catalog. Use the task ID and the notes to interpret an individual record.

[`qualification.py`](qualification.py) checks the catalog digest, task
identities, grading mechanisms and verifier paths against the upstream
checkout. The recorded mathematical status and disposition are reviewer
judgments. Checking the manifest does not independently repeat those reviews
or run the verifiers.

### Catalog indices 0 to 39

Read the `tasks` entries with `task_index` from 0 through 39 in the bundled
manifest.

### Catalog indices 40 to 79

Read the `tasks` entries with `task_index` from 40 through 79 in the bundled
manifest.

### Catalog indices 80 to 135

Read the `tasks` entries with `task_index` from 80 through 135 in the bundled
manifest.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`problem.py`](problem.py) | Load the public HorizonMath catalog into public Math task data. |
| [`qualification.json`](qualification.json) | JSON resource with `schema_version`, `benchmark`, `source_revision`, `catalog_sha256` fields. |
| [`qualification.py`](qualification.py) | Load the reviewed HorizonMath qualification manifest against its pinned catalog. |

## Preparation contract

- Dataset preparation is usable independently of evaluation registries and native agent runtimes.
- The owning preparer binds declared sources, row identities, splits, and public/private projections before evaluation.
- Keep source provenance and prepared schema identities stable; change them through the existing preparation entry point.
- See [the prepared dataset SDK](../../README.md) for executable usage and data contracts.

## Verification

Use [tests for this capability](../../../../tests/unit/data_preprocess/math/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Math and optimization preparation](../README.md).
