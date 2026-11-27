# Native observation lifecycle

The native workspace owns source inspection, a durable remote index queue,
multimodal IO, versioned prices and evaluator admission. The optional Langfuse
engine indexes admitted public evidence; Diana's Runner, scorer and Analyzer
retain execution, official-score and resource-accounting authority.

Use the paired wheels for the [workspace profile](native-research-workspace.md#install-and-operate).
The GUI wheel contains its built assets. Node is a development dependency.

## Configure a remote index

Start the explicitly prepared [optional engine](native-optional-engine.md).
Configure a server-owned target file, using protected environment references:

```json
{
  "local": {
    "base_url": "http://127.0.0.1:19300",
    "project_id": "YOUR_PROJECT_ID",
    "public_key_ref": "LANGFUSE_PUBLIC_KEY",
    "secret_key_ref": "LANGFUSE_SECRET_KEY"
  }
}
```

Pass `--observation-targets TARGETS.json` to `alpha-evaluation-dashboard`.
Authenticated deployments also grant target names through the workspace policy's
`observations` map. Project API keys must resolve to exactly the bound project.
Organization keys and mismatched projects cannot publish, query or delete.
Credentials are resolved by the server before each request.

In Research, create an index stream for a saved/live run or a native Studio,
evaluator or assistant execution ID. Collect reads complete committed records.
Publish/flush use the durable batch owner; Refresh shows its saved state.
`--observation-interval SECONDS` explicitly enables default-workspace polling.
In authenticated mode `DIANA_OBSERVATION_TOKEN` supplies a fresh scoped service
identity; `--observation-token-ref` selects another reference. Defaults start no
poller, engine, model or notification.

The queue admits 1–100 records per batch, at most 2 MiB per OTLP request,
16 MiB pending public projection and 100,000 indexed source events per stream.
Source reads are bounded at 64 MiB and individual rows at 4 MiB. Full scientific
artifacts remain available offline. Oversized index IO carries a 32 KiB public
prefix plus exact public length/digest and an explicit truncation marker.
Operational index events use admission time with zero duration; they do not
replace missing execution timing or add model token usage to parent records.

The owner queries before an initial dispatch or a replay from an older native
snapshot. An accepted response is not proof of remote visibility. Lost or
partial acknowledgements retain stable IDs, request receipts and the cursor.
After a complete scan, **Retry missing** explicitly publishes only absent IDs,
with at most three dispatches per batch. Empty pages with continuation cursors
continue scanning; oversized responses reduce the page size. Failed scans need
an operator **Recheck receipt** after repairing the engine.

A restored engine may have an older index than the native receipts. Recheck a
batch to revalidate its exact ID, source projection digest and IO. Explicit
missing-only recovery rebuilds from the retained source without model calls.
Queue lag is measured at the last collection and remains separate from job
completion. Shutdown performs a bounded final collection/flush; remaining work
stays durable and requires resumed polling or an explicit operation.

Pause before purge. Purge verifies disappearance through bounded cursor/time
windows after the deletion acknowledgement. Pending ambiguous publication
blocks deletion until reconciliation. Native backup coordinates queue admission
and stream leases; an active publisher makes the snapshot retryable. Retention
requires a purged mirror and rechecks its dependencies in the deletion transaction.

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
