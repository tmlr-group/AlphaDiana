# Native review workspace

Diana owns source-linked review evidence and immutable regression cases. Core
renders the workspace at `/research` and exposes thin `/api/research` routes.
The workspace runs locally and offline; it needs no Langfuse service or keys.

Related work: [#151](https://github.com/tmlr-group/AlphaDiana/issues/151),
[#152](https://github.com/tmlr-group/AlphaDiana/issues/152) and
[#154](https://github.com/tmlr-group/AlphaDiana/issues/154). Existing
[Diana #182](https://github.com/tmlr-group/AlphaDiana/pull/182) and
[Core #22](https://github.com/tmlr-group/AlphaCore/pull/22) remain separate
saved-workflow analysis/graph work; this change does not duplicate those domain
adapters. Open and closed issues/PRs were searched for `Langfuse`.

## Use the native flow

1. Open a run and select **Inspect & review**, or open **Research**.
2. Search its saved source rows. Pagination preserves every attempt and sample,
   including repeated tool text. Changing source bytes invalidates the cursor.
3. Inspect task, output, request and recorded sequence. A sequence edge records
   order. A call/return link requires unique exact tool-call identity. Historical
   task duration is separate from unavailable per-call timing.
4. Add selected rows to a queue with a versioned rubric. Numeric, boolean,
   categorical and text dimensions retain zero, negative, missing and error
   values. Reviewer labels are descriptive local metadata.
5. Save a draft or accept a review. Select source output text to anchor a comment;
   corrections remain suggestions in the accepted revision. Queue Back/Next saves
   a dirty form before leaving, and a failed save keeps the current form open.
6. Create a regression case from the accepted review. If the historical source
   lacks scorer settings, explicitly declare settings for the new regression.
7. Create/import/edit/archive cases and freeze an ordered selection. A freeze
   retains exact case versions, attachments, accepted reviews, rubric content
   and private scoring bindings. Later case edits and source removal do not
   change that freeze.

JSON imports are arrays of objects with `name`, `problem`, `ground_truth`,
`scorer_name`, optional `scorer_config` and `attachments` (name/base64 mapping).
CSV columns are `name,problem,ground_truth,scorer_name`; CSV explicitly creates
new cases using default scorer settings. An invalid row rejects the whole import.
The GUI exports public frozen inputs. Private scoring data stays at its owner.

## Execute a frozen regression

The `review_cases` benchmark uses the ordinary Diana runner and the exact frozen
scorer configuration. Its public task projection removes the answer and private
metadata before calling the subject. Configure the chosen agent normally:

```python
from alphadiana.results.review import ReviewWorkspace
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner

workspace = ReviewWorkspace(results_dir)
frozen = workspace.frozen(freeze_id, scoring=True)  # privileged local operator
scoring = frozen["cases"][0]
config = ExperimentConfig(
    run_id="regression-1", output_dir=output_dir,
    agent_name=agent_name, agent_version=agent_version, agent_config=agent_config,
    benchmark_name="review_cases",
    benchmark_config={"results_dir": str(results_dir), "freeze_id": freeze_id},
    scorer_name=scoring["scorer_name"], scorer_config=scoring["scorer_config"],
)
runner = Runner(config)
try:
    runner.setup()
    summary = runner.run()
finally:
    runner.teardown()
```

The public import loads the implementation in `alphadiana/results/review/`.
Its `storage.py` owns the SQLite lifecycle shared with research.

A frozen dataset uses one scorer and configuration. Source-specific environment
restoration is not reconstructed by this text/input-case benchmark. Keep
benchmark-specific environment protocols under their existing owners.

## Persistence and recovery

`results/.research-workspace/review.sqlite3` is the single native editing authority
for rubrics, queues, drafts, accepted revisions, case versions, freezes and operation
receipts. A SQLite transaction accepts the immutable review, advances its queue
revision and saves the receipt together. Repeating an identical `request_id`
returns the same result; reusing it for other content returns a conflict.
Concurrent stale writers receive an explicit revision conflict. Source JSONL,
source artifacts and official scores are never written by these operations.

Source references contain run ID, physical JSONL line and canonical row digest.
Appending new evidence preserves earlier selections; replacing a selected row
blocks a new review. Accepted receipts remain readable after source removal.
Files are bounded, relative, regular and opened without following symlinks.
The workspace directory is private (0700); the database is 0600.

For a privileged local backup, retain the returned
`{"id": freeze_id, "content": workspace.frozen(freeze_id, scoring=True)}` in
private storage. `other_workspace.restore_frozen(bundle=bundle,
request_id=...)` verifies its digest and restores identical frozen content.
This Python operator path contains scoring references; it is separate from
public GUI/API exports.

## Extraction and remaining work

Core contains the MIT-licensed Langfuse node-sizing implementation at pinned
revision `be1ddf5d142712e8245d4216452b1b57dfc905dc`, with attribution and the full
license in its source distribution and GUI wheel NOTICE. Native domain code
implements review/queue/case behavior using Diana's contracts and standard SQLite.
No Enterprise code or private server API is imported.

The extended [native research workspace](native-research-workspace.md) adds
discussions/replies/reactions/mentions and queue assignment, Studio, managed
evaluators, frozen experiments, gates, monitoring, scoped clients and governance.
Live capture/advanced graph/media and prepared environment restoration retain
their existing domain owners. A text-case freeze does not manufacture a missing
environment snapshot. See [Topics readiness](../refactor/topics-readiness.md) for the
source-gated feature assessment.
