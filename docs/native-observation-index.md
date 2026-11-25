# Native observation index

The research inspector can index committed result rows without a model or an
external engine. Select a run, then use **Index next batch**. **Poll live source**
admits at most one bounded batch every two seconds while the page stays open.
Polling defaults to off. Editors can index; viewers can query existing pages.

The index is a public projection. Original JSONL and artifact bytes remain the
source for full inspection, scoring and review. Every result retains its run,
line, row digest, task, sample and recorded attempt identity. Repeated attempts
remain separate rows. An index checkpoint does not certify job completion.

## Progress and recovery

`index.status` distinguishes not indexed, lagging, pending tail, caught up and
changed source. A row becomes eligible only after its terminating newline.
Committed bytes waiting for indexing and unfinished tail bytes appear separately.
Cancelled and late results become visible when their source rows commit.

`index.step` takes the current `expected_version` and a stable `request_id`.
Its page, checkpoint and receipt commit in one workspace transaction. Repeating
the same request returns the original receipt, including after a lost response.
An outdated version conflicts. A changed indexed prefix starts a new generation;
**Rebuild from source** explicitly starts one as well. Rebuilding starts no agent,
model, evaluator or experiment.

Each step admits at most 100 rows and 4 MiB of source. The supported run/index
profile is 64 MiB and 100,000 indexed rows. Oversized input fails admission before
committing a partial batch. Search admits up to 64 KiB of public text per row;
truncated search coverage is visible. Full source inspection keeps its own bounds.

## Queries and saved views

`index.query` provides checked cursor pages of up to 100 rows, full-text search,
typed field/score filters and deterministic sorting. A cursor retains its indexed
generation, query, source watermark and public projection digest. Appended pages
do not change the earlier cursor population. Rebuilds, changed prefixes or a new
masking policy require restarting pagination. Protected references and credentials
are removed before indexing; fresh masking also applies when querying saved pages.

Use `index.view_save` with an expected revision to save a named query and
`index.views` to reopen it. Selecting an indexed row opens the same source-bound
inspector used by ordinary saved evidence. Checked bulk selections feed the
existing review/case operations, which resolve the source digests again.

Native coordinated backups include the admitted index pages and checkpoints.
Retention previews list derived index objects. Confirmed deletion removes those
objects with the tombstone admission. A deleted run cannot be reindexed or read
through a retained cursor. Saved queries remain inert workspace objects.

This native index has no remote visibility dependency. Optional OTLP publication,
external indexing and engine upgrade qualification remain separate capabilities.
