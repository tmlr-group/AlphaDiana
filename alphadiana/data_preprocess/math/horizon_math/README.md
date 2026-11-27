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
