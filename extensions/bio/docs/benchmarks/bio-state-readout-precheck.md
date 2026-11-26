# Saved STATE readout precheck

`alphadiana.data_preprocess.bio.state_readout_precheck` owns the scientific
precheck and its read-only decision contract (issue #147). Apollo #641 consumes
the result before starting a formal STATE composition. Core needs no Bio change.

The evaluator reads saved predictions and targets. It never fits/selects a
mapper, generates predictions, calls an agent, or invokes the protected TEST
grader. Install `alphadiana[bio]` for evaluation. Loading/validating decisions
imports no inference runtime. Content checking of saved NPZ evidence also needs NumPy; it does not recompute held-out metrics.

## Task specification

`StateReadoutPrecheckSpec` and its saved decision use version 2. Hash-only version-1 evidence and decisions require explicit migration. Its exported JSON Schema is packaged at
`alphadiana/data_preprocess/bio/json/state_readout_precheck_spec.json`; the adjacent
`state_readout_precheck_decision.json` defines the decision. Unknown fields and
nonfinite JSON values are rejected. Existing task/model release IDs retain their protocol spelling; they do not replace evidence-content checks.

The task owner supplies a trusted specification with:

- `binding`: task ID, task-package/split/model-spec/checkpoint/readout digests,
  exact ordered feature IDs, cell context, control label and source-file digest,
  predicted cells per candidate, and control-cell count.
- `train_ids`, `fit_ids`, `tune_ids`, `validation_ids`, ordered `target_ids`,
  `partition_seed`, and `selection_locked_before_validation: true`. The three
  internal populations must be unique, disjoint and entirely in official TRAIN.
  Apollo independently compares `train_ids` with its actual frozen split, fit
  membership with the readout, and every binding field with resolved assets.
- Task-owned `target_meaning`, `target_units`, and
  `score_direction: larger_is_more_positive`.
- `selection_lock`, `mapper`, `predictions`, `targets`: each is
  `{ "path": "input.json", "reference_path": "approved/input.json", "format": "json" }`.
  Prediction/target references use `format: npz`. Both paths resolve from the
  specification directory and must identify separate regular files. References
  must be approved independently before execution, not copied from inputs during
  admission. JSON values and every NPZ array/key/shape/type are compared directly.
  JSON files are bounded at 32 MiB; NPZ files and their declared decoded payloads
  are bounded at 1 GiB, with at most 64 array members and a 1 MiB ZIP directory.
  ZIP64 central directories and ambiguous NumPy member aliases are rejected.
  Predictions/targets can be `null` to record missing evidence explicitly.
- `metric`: `macro_spearman` or `macro_pearson`; `minimum_metric` (strictly
  exceeded to pass); `parity_atol` (inclusive maximum absolute error).

The specification describes provenance supplied by the task owner. Its declared
selection chronology is not independently proven by a boolean or a file hash.
Retain the original selection record for scientific review; do not reconstruct
one after examining validation performance.

## Evidence formats

The frozen mapper is the existing JSON readout export: `schema_version: 1`,
`unit_id`, `task_package_digest`, `split_digest`, `model_spec_digest`, ordered
`feature_ids`, ordered `train_candidate_ids`, `refit: false`, and `mappings`
with one finite `coefficients` vector and `intercept` per target. The mapper's
fit membership must exactly match the specification. Numeric application reuses
`target_scoring.score_arrays`; an independent scalar reconstruction checks parity.

The selection-lock JSON uses `schema_version: 2`, `fit_ids`, `tune_ids`,
`validation_ids`, `partition_seed`, `selection_locked_before_validation: true`,
`mapper` (the full selected mapper values) and `predictions_reference` (the
approved prediction reference path). These values must match the actual evidence
and specification. Additional upstream provenance fields may be retained.

Prediction input is a non-pickle NumPy NPZ archive:

| Key | Required value |
| --- | --- |
| `candidate_ids` | Ordered validation IDs, never fit/tune/TEST IDs |
| `feature_ids` | Exact ordered feature axis |
| `checkpoint_sha256` | Scalar string, matching the binding |
| `cell_context`, `control_label`, `control_sha256` | Scalar strings, matching the binding |
| `cells` | Finite array `[validation candidates, predicted cells, features]` |
| `controls` | Finite array `[control cells, features]` |

Target input is a separate non-pickle NPZ archive with ordered `candidate_ids`,
ordered `target_ids`, scalar `task_package_digest` and `split_digest`, and finite
`values` of shape `[validation candidates, targets]`. There are no TEST values
in this input. Large matrices/targets remain in experiment storage outside Git
and outside agent-visible artifacts.

Formatting changes, object-key order and NPZ compression/member order do not
change evidence values. Changed coefficients, axes, populations or numerical
cells are rejected. Duplicate JSON members, nonfinite values, object arrays and
malformed or oversized array headers are rejected before admission. Array comparison
uses private temporary NPY files and bounded buffers instead of materializing both
prediction tensors in memory. Allow temporary disk space for two decoded arrays;
the files are removed after each comparison.

## First task: K562 STATE64 + Ridge alpha 100

Set `profile: k562-state64-ridge100-v1`. This profile binds the issue's constants:

- `replogle_k562_essential_full-seed1`, `k562`, `non-targeting`, 2,000 ordered
  features, 64 predicted cells per validation gene and 64 controls.
- 686 fit / 229 tune / 229 validation genes, all in TRAIN, partition seed 42,
  50 Hallmarks, target meaning `signed Hallmark mean_diff`.
- The reviewed checkpoint and frozen `expanded_cells64_strong` Ridge-alpha-100
  readout, without affine calibration or refit. Set `profile_reference` to the
  independently approved version-2 specification for these exact assets. The
  approved specification must omit `profile_reference` (no self/recursive
  approvals). The complete scientific specification must match it; its evidence references must
  point to the approved mapper, predictions, targets and selection record.
  References in that approval resolve from its own directory; registered data
  contents are compared too, not just relative path strings. Missing
  approval/evidence cannot produce Ready. Do not generate this approval from a
  candidate specification during evaluation.
- All 50 correlations defined, macro Spearman **greater than zero**, parity
  error at most `1e-6`, and complete matching finite evidence.

The full run's 502 candidates (332 supported, 170 explicitly unsupported) are
distinct from the 229 TRAIN-held-out precheck genes. This component does not
change the full run's candidate-support policy. The scientific rule remains
subject to the issue's reviewer decision. Release identifiers alone supply
neither validation performance nor a Ready result.

## Produce, save and consume

From the prepared specification, explicitly evaluate once:

```sh
python -m alphadiana.data_preprocess.bio.state_readout_precheck \
  --spec /experiment-assets/precheck-spec.json \
  --out /experiment-results/readout-precheck/v2/run-001
```

The new run directory contains `run.json`, `config.json`, `metrics.json`,
`decision.reference.json`, `decision.json`, and an `evidence/` directory holding
read-only copies of the exact bytes evaluated. This retains another copy of the
mapper, selection record, predictions and targets. Publication uses the captured
payloads, never rereads possibly changed source files. The returned decision has
`publication_status: published`, a unique `evaluation_id` and its
`evidence_archive` paths. An evaluated Ready object alone cannot admit inference.
`save_precheck_run` returns the published decision; retain that return value.
The reference is written from those decision values; `decision.json` is published
last as the commit marker. JSON files are written atomically.
An existing run directory is never overwritten. Exit 0 means Ready; exit 2 means
Not ready, Inconclusive or invalid specification. An invalid specification has
an explicit `run.json` failure and no fabricated decision.

Missing evidence yields Inconclusive. Bad alignment, corrupted evidence,
nonfinite/undefined scores, excessive parity error, or a nonpositive first-task
metric yields Not ready. Every attempt is retained, including negative results.

`load_precheck_decision(path, expected_decision=..., expected_spec=...,
expected_binding=..., evidence_base=..., archive_base=...)` compares the actual saved decision with
independently approved values, checks the complete specification/binding and
published Ready result, then compares every evidence file with both its approved
reference and its frozen evaluated copy. Retain the whole producer run directory.
When relocating a decision, set `archive_base` to that original directory;
otherwise it defaults to the decision's parent.
Apollo supplies `expected_mapper_values` to this same load call: the actual
runtime mapper is compared against the already verified payload in memory.
It reads array values for consistency but never applies the mapper, fits a model
or recomputes a metric. `digest` properties remain protocol identifiers only.

Apollo per-unit `precheck_spec` and `precheck_decision` bindings use `path` and
`reference_path`, both with JSON format. Point the spec reference at an
independently approved copy of the original input JSON. A normalized producer
`config.json` can contain extra defaulted fields and is not interchangeable with
that raw input. `decision.reference.json` references the published decision. Apollo captures the
consumed decision's actual values in preflight and the prediction lock, then
checks the locked copy before grading. Missing or mismatched decisions invalidate
grading rather than supplying numerical zeroes. Its content-aware capture adds
`content_version: 1`, `preflight_content`, and per-episode `receipt_content` and
`scores_content`; offline imports require an independently approved lock reference.

File references do not freeze later approvals across different workflow runs.
Use a new run ID for an offline `apollo_run` capture; saved scores cannot be reused
with mutable reference paths.

The content-aware Apollo capture has a shared 128 MiB serialized lock limit and
8 MiB per-episode limit across publication, grading and offline import. Ordinary
JSON references keep their 32 MiB default budget.
