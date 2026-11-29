# Native observation lifecycle

The workspace indexes committed run rows and execution events, supports full
input/output inspection, and admits versioned pricing and evaluators. Diana
owns these capabilities and preserves its Runner, scorer and Analyzer as the
authorities for execution, official scores and resource accounting.

## Index committed observations

In Research, open **Observation streams**. Create a stream for a saved or live
run or a Studio, evaluator or assistant execution. Collect committed source
rows, then advance or flush the batches. The native target, `workspace`, uses
the current workspace database. The authenticated workspace identity scopes
every operation. Viewers can read a stream through `observation.query`.
Managers can prepare, collect, advance, reconcile, pause, resume and purge.

`--observation-interval SECONDS` enables default-workspace polling. In
authenticated mode `DIANA_OBSERVATION_TOKEN` supplies a fresh scoped identity.
Use `--observation-token-ref` to select its environment reference. Without an
explicit interval, use the manual operations.

The index admits up to 100 committed rows and 2 MiB per batch, and up to 100,000
records per stream. Oversized input/output retains a bounded public prefix,
length and digest. Exact scientific artifacts remain at their source. Native
row identities bind the source projection and make repeat publication safe.
The next poll reuses committed receipts. Pausing stops collection; purging a
paused stream removes its derived index. Index progress is separate from job
completion and execution timing.

Private workspace bundles include indexed rows and batch receipts. Old
publication receipts are readable as archived streams. Create a new native
stream from the original source to rebuild the projection. Clear any old
external retention dependency with the deployment that owns it before retiring
that deployment.

## Full IO and media

Research's **Full IO and media** tab reads the same masked public projection by
JSON path, in pages of at most 65,536 bytes. Later pages bind the full projected
payload digest. Downloads join bytes before UTF-8 decoding. Inspection previews
admit 64 KiB of text and 100 entries per array and disclose partial coverage.
The original `inspect` API remains available for compatible callers.

Raw, structured JSON and Markdown views share source selection. Markdown ignores
HTML and renders image/link references without fetching resources. Two-payload
comparison accepts exact source references and public JSON paths, returns full
digests, the first differing byte and bounded surrounding text. Protected paths
are unavailable rather than an alternate route to scoring references.

Media listing does not open attachments. Opening a source-local input checks the
saved digest, a 4 MiB read bound, regular-file access and symlink/path containment.
Missing, changed, expired, unsafe and remote-only references keep distinct states.
Image/audio/video previews use verified local bytes and browser blob URLs.
HTML/SVG/unknown files are download-only. Arbitrary remote URLs are never fetched.
Captured data URLs and uploaded supplements follow the same MIME-signature policy.
Uploaded supplements are explicitly separate from captured inputs, bounded at
4 MiB each and 64 MiB encoded per workspace, and retained in the native snapshot.
Source deletion rechecks and removes the source-bound upload revisions.

## Model prices

An administrator saves exact model/provider IDs, a date, price provenance and USD
rates per million input/output/cache-read/cache-write tokens. Catalog versions
are immutable. No provider prices are invented or automatically downloaded.
Estimates consume canonical Analyzer physical requests, including recorded failed
attempts/retries, and deduplicate a shared execution identity across selected runs.
Input counts include cache counts; distinct cache rates require an actual cache
breakdown. An absent breakdown stays unknown. Identical admitted input rates can
price the combined input without fabricating cache category counts.

Provider-reported attempt costs are shown separately from catalog estimates.
Missing usage/model/capture coverage does not become zero or a complete total.
Known zero usage remains zero. **Freeze price report** retains the exact catalog,
source digests, physical-call population and estimates. Reopening that report
makes no model calls; a later catalog version produces a new report.

## Evaluator activation and recovery

Save an enabled versioned evaluator rule in Studio. Preview, direct preparation,
live activation and historical backfill share its filters, seeded sampling,
source IDs, rubric, protocol and protected-reference-free projection.
Builtins and typed decisions use admitted bounded operations. Generic host code
is rejected unless its owning sandbox integration is provided.

Create a lifecycle activation with a lifetime sample limit and model-call limit.
Live mode excludes the exact population seen at admission; backfill includes it.
Only one active/paused activation per rule is admitted. Saving another rule
version pauses the old activation before new dispatch. Pause stops new admission;
retire is terminal. Existing admitted execution receipts remain inspectable.

Model work requires an explicit output-token/deadline budget. **Dispatch within
this budget** opts into existing Core-backed native execution; preparation alone
starts no model. `--evaluation-interval SECONDS` enables server polling, with
`DIANA_EVALUATION_TOKEN` or `--evaluation-token-ref` revalidated for every admission
and dispatch. The fair cursor survives restart. Polling is disabled by default.

Lifetime reservations are committed before preparation and survive crashes,
duplicate ingestion, cancellation, provider failure and unknown completion.
Recovery reuses the exact batch receipt and never refunds an uncertain call.
Prepared/running work remains under `execution.start/cancel/recover`; failed or
unattempted evaluation scores remain typed and source-bound. An unusable paused
reservation can be explicitly abandoned after cancelling active execution; its
spent capacity and history remain retained. No evaluator writes official scores.
Evaluator and assistant traces are excluded from the rule population by default.

An optional `price_budget` pins a catalog version and `max_estimated_usd`. It
reserves a declared 128 KiB input allowance plus the admitted output ceiling per
call, using the maximum input/cache rate. Oversized frozen messages are rejected.
This is a catalog estimate reservation, separate from provider billing. Changed
catalogs cannot expand an existing activation's allowance. Idle and exhausted
budgets have different outcomes. Retention blocks live/pending activations and
rechecks their version and execution dependencies inside the deletion transaction.

All operations use `ResearchService.execute`, the scoped HTTP operations, and
the existing `alpha-workspace call`/MCP clients. Viewer reads, editor attachment
uploads, administrator target/catalog admission and evaluator execution retain
the same workspace permissions.
