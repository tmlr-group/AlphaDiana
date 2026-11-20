# Inspect retained Bio exchanges

`alphadiana.results.bio.saved_episode.read_saved_episode` reads retained episode files
into Diana's existing saved-provider evidence contract. It verifies exact
request/response/message correlation and an optional operator-verified SHA256
inventory. Reads are confined to named regular files with a cumulative 64 MiB
limit and at most 500 retained responses. A final reread rejects changing source
bytes. The reader executes no tools, model calls, mapper or scorer.

```python
from alphadiana.results.bio.saved_episode import read_saved_episode
from alphadiana.results.bio.observations import inspect_bio_trace

snapshot = read_saved_episode(
    "retained-episode",
    identity={
        "task_id": "retained-task",
        "sample_index": 0,
        "attempt_id": "retained-attempt",
        "execution_id": "retained-execution",
    },
    expected_sha256=verified_file_hashes,
)
report = inspect_bio_trace(
    snapshot["evidence"]["saved_provider_trace"], snapshot["record"]["predicted"]
)
```

Supply identity explicitly. An operator-bound historical identity must not be
presented as a newly captured runtime task ID. The returned record has unavailable
official scoring; saved published effects are outputs, not new benchmark scores.
The returned evidence binds the existing `workflow_evidence` artifact interface.
Each retained request, response, timing, controller and published-output source
has a file digest and pointer. Keep originals and this derived snapshot private.

Python inspection, the `DeliveredObservations` Analyzer plugin, structured report
export, `workflow.report` and native graph details use the same report owner.
Reports without figures export without loading Matplotlib. Figure-producing
plugins retain the declared optional analysis dependency.

For each tool, the report distinguishes produced return bytes, the content
actually present in later saved requests and verified recall references. Page
offsets, lengths, advertised completeness and recall instructions are retained.
The union counts each verified character interval once. Sorted compact JSON is
an explicit representation: its lengths and offsets are separate from raw native
serialization. Unknown transformations are not treated as full context.

`evidence_recall` links require the original call ID, digest, representation,
offset and exact text slice to agree. A recall result can itself be paginated in
the next model request. In that case the report preserves the produced recall,
its own supplied-page coverage and the unknown mapping of a partial serialized
recall into original characters. It does not mark the whole recalled text as
supplied. Verbatim, fully verified recall intervals can extend original coverage.

Failure rows retain their next request to the same tool, changed arguments and
recorded status. The comparison basis is explicit; a later successful call does
not change the earlier failure. Undeclared statuses stay unknown.

Actual saved controller settings without a supported resolution rule retain
unknown materialization lineage. A declared `bio-state-patch.v1` rule separately
resolves ordered numeric overrides and `retain_state` references with source
pointers. Numerical agreement is reported independently. Missing absolute
timestamps stay unknown; saved request durations, episode boundary declarations
and STATE receipt milliseconds retain their own scopes.
