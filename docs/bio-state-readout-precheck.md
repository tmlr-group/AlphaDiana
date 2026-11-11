# Saved STATE readout precheck

`alphadiana.data_preprocess.bio.state_readout_precheck` owns the scientific
precheck and its read-only decision contract (issue #147). Apollo #641 consumes
the result before starting a formal STATE composition. Core needs no Bio change.

The evaluator reads saved predictions and targets. It never fits/selects a
mapper, generates predictions, calls an agent, or invokes the protected TEST
grader. Install `alphadiana[bio]` for evaluation. Loading/validating decisions
requires Pydantic and the standard library; it imports no scientific runtime.

## Task specification

`StateReadoutPrecheckSpec` is version 1. Its exported JSON Schema is packaged at
`alphadiana/data_preprocess/bio/json/state_readout_precheck_spec.json`; the adjacent
`state_readout_precheck_decision.json` defines the decision. Unknown fields and
nonfinite JSON values are rejected. SHA256 fields use `sha256:` plus 64 hex digits.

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
  `{ "path": "relative/or/absolute/path", "sha256": "sha256:..." }`.
  Relative evidence paths resolve from the specification file's directory.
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

The selection-lock JSON contains `schema_version: 1`, `fit_ids`, `tune_ids`,
`validation_ids`, `partition_seed`, `mapper_sha256`, `predictions_sha256`, and
`selection_locked_before_validation: true`, matching the specification exactly.
It may retain additional upstream provenance fields.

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

These formats describe the implemented input boundary. The real K562 archive
has not been inspected or qualified locally. Its original bytes must match the
locked digest and this boundary before any scientific result can be claimed.
Converting an incompatible upstream archive changes its digest and requires a
reviewed provenance/contract update; changing a hash to make it pass is invalid.

## First task: K562 STATE64 + Ridge alpha 100

Set `profile: k562-state64-ridge100-v1`. This profile binds the issue's constants:

- `replogle_k562_essential_full-seed1`, `k562`, `non-targeting`, 2,000 ordered
  features, 64 predicted cells per validation gene and 64 controls.
- 686 fit / 229 tune / 229 validation genes, all in TRAIN, partition seed 42,
  50 Hallmarks, target meaning `signed Hallmark mean_diff`.
- Checkpoint `ca790099b46a87999bd030af24805cd48f8601b3d5eb17724ea4335dad3d7d60`.
- Frozen `expanded_cells64_strong` Ridge-alpha-100 readout, no affine calibration
  or refit, SHA256 `436126b66f4a119396d462a2e391f1a813fea0a19f6b86f0f8220635cacbff78`.
- Prediction SHA256 `09715f130202af318863708d7338f55dc4a53793af60bba39b396d67b250aa0b`.
- All 50 correlations defined, macro Spearman **greater than zero**, parity
  error at most `1e-6`, and complete matching finite evidence.

The full run's 502 candidates (332 supported, 170 explicitly unsupported) are
distinct from the 229 TRAIN-held-out precheck genes. This component does not
change the full run's candidate-support policy. The scientific rule remains
subject to the issue's reviewer decision. The source export/digests alone supply
neither validation performance nor a Ready result.

## Produce, save and consume

From the prepared specification, explicitly evaluate once:

```sh
python -m alphadiana.data_preprocess.bio.state_readout_precheck \
  --spec /experiment-assets/precheck-spec.json \
  --out /experiment-results/readout-precheck/v1/run-001
```

The new run directory contains `run.json`, `config.json`, `metrics.json` and
`decision.json`. Files are atomically published and the decision is written last.
An existing run directory is never overwritten. Exit 0 means Ready; exit 2 means
Not ready, Inconclusive or invalid specification. An invalid specification has
an explicit `run.json` failure and no fabricated decision.

Missing evidence yields Inconclusive. Bad alignment, corrupted evidence,
nonfinite/undefined scores, excessive parity error, or a nonpositive first-task
metric yields Not ready. Every attempt is retained, including negative results.

`load_precheck_decision(path, expected_sha256=..., expected_spec=...,
expected_binding=..., evidence_base=...)` validates bytes, exact specification,
resolved identities, Ready disposition and evidence-file hashes. It never loads
prediction arrays, invokes the mapper, or recomputes the metric. `decision.digest`
is the canonical semantic digest; `file_digest(path)` covers exact saved bytes.
Both are retained by Apollo. A changed result-affecting identity needs a new
decision rather than reinterpretation of the old one.

Apollo per-unit assets add `precheck_spec` and `precheck_decision` file bindings.
Their SHA256 spelling follows Apollo's existing format (hex without `sha256:`).
Apollo saves the consumed decision bytes before worker startup, binds them into
preflight and the predictions lock, and grades against that locked snapshot.
Missing or mismatched decisions are invalid grading inputs, never scientific zeroes.

## Validation boundary

Constructed fixtures cover two target/metric configurations, membership and
identity failures, missing/corrupted evidence, numerical parity, JSON Schema,
read-only loading, CLI outcomes, and the installed Diana-to-Apollo contract.
Their successful decisions are fixture results. They do not establish real K562
readiness or authorize a GPU, paid-model or protected TEST run.
