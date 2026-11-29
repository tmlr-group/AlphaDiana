# Inspect retained Bio exchanges

`alphadiana.results.bio.saved_episode.read_saved_episode` reads retained
episode files into Diana's saved-provider evidence contract;
`alphadiana.results.bio.observations.inspect_bio_trace` then reports what each
tool produced and what the model was actually given. Neither executes tools,
model calls, a mapper or a scorer.

## Usage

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

- Supply `identity` explicitly. An operator-bound historical identity must not
  be presented as a newly captured runtime task ID.
- `expected_sha256` is an optional operator-verified SHA-256 inventory.
- Keep the original files and the derived snapshot private.

The same report owner backs Python inspection, the `DeliveredObservations`
Analyzer plugin, structured report export, `workflow.report` and native graph
details. Reports without figures export without loading Matplotlib;
figure-producing plugins keep the declared optional analysis dependency.

## Reader guarantees

- Verifies exact request/response/message correlation and, if given, the SHA-256
  inventory.
- Reads only named regular files, up to 64 MiB cumulative and 1–500 retained
  responses. A final reread rejects source bytes that changed.
- The returned record has no official scoring: saved published effects are
  outputs, not new benchmark scores.
- The returned evidence binds the existing `workflow_evidence` artifact
  interface. Each retained request, response, timing, controller and
  published-output source has a file digest and pointer.

## Report contents

### Tool content coverage

For each tool the report separates:

- the produced return bytes;
- the content actually present in later saved requests;
- verified recall references.

Page offsets, lengths, advertised completeness and recall instructions are kept.
The union counts each verified character interval once. Sorted compact JSON is
an explicit representation whose lengths and offsets are separate from raw
native serialization. Unknown transformations are not treated as full context.

### Evidence recall

- An `evidence_recall` link requires the original call ID, digest,
  representation, offset and exact text slice to agree.
- A recall result can itself be paginated in the next model request. The report
  then keeps the produced recall, its own supplied-page coverage, and the
  unknown mapping of a partial serialized recall back to original characters; it
  does not mark the whole recalled text as supplied.
- Verbatim, fully verified recall intervals can extend original coverage.

### Failures

- Failure rows keep their next request to the same tool, the changed arguments
  and the recorded status. The comparison basis is explicit.
- A later successful call does not change the earlier failure.
- Undeclared statuses stay unknown.

### Controller lineage and timing

- Saved controller settings without a supported resolution rule keep unknown
  materialization lineage.
- A declared `bio-state-patch.v1` rule resolves ordered numeric overrides and
  `retain_state` references with source pointers. Numerical agreement is
  reported separately.
- Missing absolute timestamps stay unknown. Saved request durations, episode
  boundary declarations and STATE receipt milliseconds each keep their own
  scope.
