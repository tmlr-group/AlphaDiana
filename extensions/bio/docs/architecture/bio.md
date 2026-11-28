# Bio evaluation: first delivery of issue #135

Curated KG import/query contracts are described in
[Bio knowledge graphs](../benchmarks/bio-knowledge-graphs.md).

Diana composes PerturbHD through its existing Benchmark, Agent, Scorer, Runner
and ResultStore. It supports saved/direct methods and tool-assisted Pi answers
under the same candidate-score and continuous Recall contracts. Scientific
tools run in Apollo, outside Pi. Diana owns KG curation/query contracts and
Apollo exposes task-bound KG tools. Real VC execution, KG fusion and additional
models retain their separate acceptance work.

## Run the constructed example

Install the compatible Core/CLI provider and `alphadiana[bio,analysis]` in an
isolated environment. The example creates synthetic inputs and evaluates them
without a model, GPU, network request or real protected TEST labels:

```sh
python -m alphadiana.workflows.bio_example --output /new/constructed-bio-run
```

It runs public TRAIN-mean and constructed saved-STATE methods through the same
Python API and scorer. The output contains two existing Diana JSONL run stores,
their run manifests, and the inputs needed to reopen the comparison. Successful
records retain `correct: null`, `score_status: valid_scored`, Recall@Budget at
5% as `score`, and Recall@FDR at 20% in benchmark metrics. These are development
fixtures, not K562 performance measurements or a scientific Ready decision.

For the real CLI path, prepare a new directory and run one generated recipe:

```sh
python -m alphadiana.workflows.bio_example --prepare-only --output /new/bio-cli-inputs
alpha-eval run /new/bio-cli-inputs/train_mean.yaml
alpha-eval run /new/bio-cli-inputs/artifact.yaml
alpha-eval report /new/bio-cli-inputs/results
```

The Core CLI companion change displays named metrics and handles absent binary
accuracy/Pass@k fields. Existing binary benchmarks retain their reports.

The Python recipe is the existing composition:

```python
import alphadiana as ad

results = ad.runner(
    run_id="bio-baseline", output_dir="results", max_concurrent=1,
    num_samples=1, task_retries=0, strict_report=True,
).compute(
    data=ad.dataset("perturbhd", manifest={"path": "manifest.json", "sha256": "sha256:...", "reference_path": "manifest.approved.json"}),
    agent=ad.agent("direct_bio", version="v1", mode="train_mean"),
    scorer=ad.scorer.create("perturbhd", allow_constructed_fixtures=True),
)
```

`allow_constructed_fixtures` defaults to false. Real protected evaluation never
uses the host-side synthetic-label path. A fixture declaration is an explicit
development choice, not proof that an arbitrary supplied dataset is synthetic.

## One public task, one score artifact

The content-bound manifest contains versioned public tasks and evaluator references.
`BioPublicTask` pins dataset/source revision, official split and task/split
digests, cell context, ordered candidates/targets, declared TRAIN membership,
public TRAIN examples, unsupported-candidate IDs and score direction.

TRAIN and candidate populations must be disjoint. Every target has unique public
TRAIN examples. Unsupported STATE candidates remain in the complete output and
score population; missing model coverage never means an implicit numerical zero.

`BenchmarkTask.ground_truth` is an opaque answer-binding ID derived only from
public task identity, not a hash of labels. Trusted task metadata holds a bound
manifest reference. `public_task()` removes both the answer binding and evaluator
metadata before dispatch. Raw protected effects/labels are absent from public
tasks, canonical tasks, run manifests, records and logging.

For Pi, the manifest task also declares nonempty, unique `mcp_tool_grants` and
an `agent_method` with `kind: agent`, a method name and source revision. These
are operator inputs, not values chosen by the model. The public projection
reloads their content-bound manifest, exposes the grants, task digest and answer
schema, and constrains the answer's method to that declared identity. Editing
runtime task metadata cannot expand grants. Public scientific task digests are
unchanged by these optional transport declarations.

`bio.candidate_scores.v1` records the public task digest, exact ordered candidate
and target axes, method identity and one finite score per ordered pair. The scorer
refuses missing/repeated/reordered rows, foreign task IDs, nonfinite scores or
undeclared method capabilities. Large expression matrices remain upstream assets.
These contracts are packaged as JSON Schemas in `alphadiana/bio/json`:

```sh
python -m alphadiana.benchmarks.bio.schema_export
python -m alphadiana.benchmarks.bio.schema_export --write  # owner development only
```

The baseline computes a mean per target using public TRAIN examples and applies
that value to every candidate. It does not fit a readout or access labels. STATE
artifacts retain checkpoint/model/readout/feature/control/sampling identities.
Diana does not implement another VC predictor or numerical STATE readout.

## Select a saved method

`direct_bio` supports these modes:

- `train_mean`: the deterministic public TRAIN baseline.
- `gears`: consume a hash-bound GEARS `bio.candidate_scores.v1` JSON artifact or project a locked GEARS prediction bundle (`gears-bio-lock-v1` / `gears-perturb-registry-v1`) onto the task's ordered candidate/target index.
- `artifact`: consume an independently approved `bio.candidate_scores.v1` JSON artifact.
- `apollo_run`: import a content-aware Apollo `predictions.lock.json` v2 unit.
- `celloracle`: run a deterministic ridge and mean-propagation approximation on
  constructed PerturbHD fixtures.
- `gwas_prior`: rank candidates from task-bound synthetic L2G evidence.

The scorer admits a non-agent method (`baseline`, `state`, `gears`, `gwas_prior`,
`celloracle`) only with the matching `direct_bio` execution record: the response
metadata must carry that mode's `execution_mode`, the same method identity and the
public task digest. An agent's free-text answer therefore cannot claim a saved or
deterministic method; agent answers use `kind: agent` and a task-bound tool session.

`agent.config.artifacts` maps task/unit IDs to file bindings. Each saved mode
checks its primary input against a `reference_path`. The GEARS, GWAS prior, CellOracle
fixture and ordinary artifact bindings also carry a `sha256` field.
The CellOracle fixture's spec references independently approved copies of
its Base GRN, control and readout within the spec directory.
The operator chooses these paths. Relative paths resolve from the working
directory, or from the spec directory for nested fixture inputs.

For a GEARS prediction bundle, place the NPZ beside the bundle JSON or in a
subdirectory. Set `predictions_path` relative to that JSON and set
`predictions_sha256` to `sha256:` followed by the full-file checksum. Generate
the outer `sha256` binding after updating the JSON. Direct Bio verifies the
entire NPZ before decoding it. To migrate a registry with only
`predictions_fingerprint` or an absolute path, export a relative
`gears-bio-lock-v1` JSON for Direct Bio and retain the original registry for
`gears_perturb`.

The Apollo importer compares actual preflight, decision snapshot, episode receipt and
score-file values against independently approved captured values, checks task/method identities, selects complete `agent_state`
episodes and projects every candidate/target score. It imports no Apollo runtime
and invokes no mapper, model or scientific precheck. It consumes Apollo's locked capture format; older unlocked captures need an explicit reviewed export,
not a guessed identity or substituted digest.

The CellOracle fixture uses a control mean. Official CellOracle propagates
perturbations per cell and applies a floor of zero to final expression.
The fixture emits method name `constructed_celloracle_grn_ridge` and can only be
scored on the constructed evaluator.

The fixture readout records a digest of the decoded control matrix, GRN
edges, public training examples and simulation parameters used to fit it. Replay
rejects mismatches even if each file matches its approved reference. Regenerate
readouts produced before the fit digest was required. The CellOracle method in
the candidate-score schema has its own fields; existing baseline, STATE, GEARS
and agent payloads retain their existing fields.

## Run a synthetic GWAS prior on PerturbHD

Use `direct_bio` with `mode: gwas_prior` and bind the generated
`gwas-prior.json` and its approved reference under the task ID in
`agent.config.artifacts`. The file
declares `synthetic: true`, the public task digest, an explicit target-to-trait
map, and L2G-style locus rows already expressed on the task's candidate axis.
The example invents its evidence independently of the scorer's fixture labels.

For each mapped target and candidate, the prior takes the highest score across
supplied loci. Candidates with no evidence tie below every supplied score,
including zero. An unmapped target has no GWAS ranking and all its candidates
tie. The method records the evidence hash and number of covered candidates per
target. The scorer rejects coverage that disagrees with the submitted scores.
PerturbHD still evaluates the full frozen task. Only explicitly admitted
constructed fixtures can be scored. The synthetic fixture exercises the ranking and scoring interfaces.
Use a new run ID when replacing approved GWAS evidence.

## Use Pi with Apollo tools

Pi and Diana's `apollo` agent both use this path: the same operator
`tool_session`, task grants and receipt check (see the
[Apollo adapter guide](../../../../docs/harnesses/apollo.md#bio-perturbhd-tasks-with-tools)).

Configure a task-scoped MCP `tool_session` using the
[Pi MCP tool guide](../../../../docs/harnesses/pi-mcp-tools.md).
The operator allowlist must contain every task grant. Public projection occurs
through the ordinary Runner path; Pi calls the tools and submits the same
`bio.candidate_scores.v1` answer consumed by the PerturbHD scorer. No Bio branch
is added to Runner or the Pi wire protocol.

An agent method example is:

```json
{
  "mcp_tool_grants": ["state_predict", "response_analyze", "effect_to_hit_rank"],
  "agent_method": {"kind": "agent", "name": "pi", "source_revision": "my-pi-deployment-v1"}
}
```

The scorer requires the expected method, a closed task-bound MCP session and
at least one successful evidence call. Failed tools cannot become a fabricated
scientific zero or a valid score with invented evidence. Manifest changes or
changed Pi model/tool configuration require a new run ID; credential rotation
and disposable workspace changes do not change the method identity.

Protected tasks granting `state_predict` must pass the saved precheck before
the agent/MCP service starts. Final STATE-backed answers must retain matching
readout/checkpoint/control identities, actual feature IDs and a schema-validated `precheck_decision_json` document. The provider factory
continues to own scientific resources and their binding to that decision.
`direct_bio.apollo_run` remains an explicitly offline importer; it is not used
to simulate this live tool path.

`alphadiana.testing.bio_pi_fixture` is an explicitly synthetic flow fixture:
four candidates and one target with a constructed predictor behind Apollo's
real MCP service. It is for checking composition, never STATE model quality.

## Protected scoring and provenance

A manifest task's evaluator is either an explicitly constructed fixture with
independently approved synthetic labels, or `protected` with a Ready `freeze_root` and a
persistent `ledger_root`. A manifest cannot mix the two modes.

Protected task loading reuses Diana's canonical Ready-freeze dataloader and
validates public identity, source/split, TRAIN membership and the complete frozen
index. Its scorer reuses `build_final_evaluator` and the canonical protected image
binding. No real labels are loaded in the host or placed in an AgentTask.

The selected method and public TRAIN baseline are evaluated together by the
existing `FinalEvaluationBundle`, under **one** existing test-once claim. Baseline
and candidate metrics are retained in the same score record. Do not run separate
formal arms against the same TEST scope: the second call is rejected. Protected
runs require one sample, no retries and no redo. Preserve the original shared
ledger; a backend failure still consumes its claim.

Formal saved-STATE scoring additionally consumes the matching saved readout
decision through the upstream Diana precheck API (PR #180). An absent provider,
missing/non-Ready/mismatched decision or changed method identity blocks the
protected call. Fixture integrations and simple baselines do not imply readout
readiness. The actual K562 assets and container still need their own qualification.

ResultStore and Artifacts retain references/digests, numeric outputs, failure
status and provenance. Fixture rescoring appends a separate history and preserves
source records. Protected rescoring refuses another TEST invocation. Changed
manifest bindings require a new run ID, preventing checkpoint reuse of stale
scores. Original inputs must remain available for content checks. Constructed-fixture
scoring saves a private read-only label reference beside the fixture inputs; result
rows retain only that path, never label values. Each private task records its
admitted entry values and rechecks them before projection/scoring and resume. Resume compares the actual labels
with that scored reference. Offline GEARS/Apollo captures require a new run ID.

## Continuous result semantics

A scorer explicitly declares a v1 continuous `score_contract` and primary metric.
Successful `score_metadata.metrics` must contain finite named values with `score`
equal to the primary metric and `correct: null`. Ordinary nullable results do not
automatically become valid continuous scores.

Failure evidence takes precedence. Missing scores, invalid metadata, scorer
errors and timeouts remain unscored/failed; binary legacy timeout-zero rules do
not manufacture a continuous measurement. Latest-attempt selection never revives
an older successful result after a later failure.

RunSummary, reliability statistics, Markdown, the default Analyzer and CLI expose
named Recall metrics. Accuracy/Pass@k are null or omitted for continuous runs.
A valid measured zero remains zero; no measurement remains absent. Binary and
continuous score domains cannot be silently averaged within one run.

## Remaining capabilities

A real captured STATE artifact, live scientific model assets and the complete
Ready-freeze/protected-image handoff remain to be qualified. A versioned KG/fusion
comparison, another VC adapter and an expression benchmark are separate deliveries.

Approved JSON inputs are compared structurally with separate reference files;
legacy release identifiers do not validate their contents. Saved state readout
admission uses version 2 and also compares actual NPZ values, axes and shapes.
Pi/direct configuration identity v2 retains redacted settings rather than a
fingerprint. Hash-only cached identities require a new run ID. Offline Apollo
captures use the content-aware lock and a separate approved lock reference;
reusing their saved scores requires a new run ID.
