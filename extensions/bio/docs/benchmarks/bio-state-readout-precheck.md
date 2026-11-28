# Saved STATE readout precheck

`alphadiana.data_preprocess.bio.state_readout_precheck` decides whether a frozen
STATE readout is good enough to start a formal STATE composition. It scores
saved validation predictions against saved targets and publishes a read-only
decision that Apollo checks before grading. Core needs no Bio change.

The evaluator only reads saved evidence. It never fits or selects a mapper,
generates predictions, calls an agent, or invokes the protected TEST grader.

- Install `alphadiana[bio]` for evaluation.
- Loading and validating a decision imports no inference runtime. Checking the
  content of saved NPZ evidence also needs NumPy; it does not recompute
  held-out metrics.

## Run once

From a prepared specification (see below), evaluate exactly once into a new
run directory:

```sh
python -m alphadiana.data_preprocess.bio.state_readout_precheck \
  --spec /experiment-assets/precheck-spec.json \
  --out /experiment-results/readout-precheck/v2/run-001
```

| Exit code | Meaning |
| --- | --- |
| `0` | Ready |
| `2` | Not ready, Inconclusive, or invalid specification |

| Outcome | Cause |
| --- | --- |
| Inconclusive | Missing evidence: any of `selection_lock`, `mapper`, `predictions` or `targets` is `null` or its file is absent; approved or profile-reference evidence is missing; or the evaluation dependencies are not installed (`alphadiana[bio]`). |
| Not ready | Bad alignment, corrupted evidence, nonfinite or undefined scores, excessive parity error, or (first task) a nonpositive metric. |
| Invalid specification | `run.json` records an explicit failure; no decision is fabricated. |

Every attempt is retained, including negative results. An existing run
directory is never overwritten.

## Specification

`StateReadoutPrecheckSpec` and its saved decision use schema version 2.
Hash-only version-1 evidence and decisions require explicit migration.

- Schemas: `alphadiana/data_preprocess/bio/json/state_readout_precheck_spec.json`
  (specification) and the adjacent `state_readout_precheck_decision.json`
  (decision).
- Unknown fields and nonfinite JSON values are rejected.
- Existing task/model release IDs keep their protocol spelling; they do not
  replace evidence-content checks.

The task owner supplies a trusted specification with these fields:

| Field(s) | Content and rules |
| --- | --- |
| `binding` | Task ID; task-package, split, model-spec, checkpoint and readout digests; exact ordered feature IDs; cell context; control label and source-file digest; predicted cells per candidate; control-cell count. |
| `train_ids`, `fit_ids`, `tune_ids`, `validation_ids` | The three internal populations (fit, tune, validation) must be unique, disjoint and entirely in official TRAIN. |
| `target_ids` | Ordered target IDs. |
| `partition_seed`, `selection_locked_before_validation` | The latter must be `true`. |
| `target_meaning`, `target_units` | Task-owned. |
| `score_direction` | `larger_is_more_positive`. |
| `selection_lock`, `mapper`, `predictions`, `targets` | Evidence references (see below). `predictions` and `targets` may be `null` to record missing evidence explicitly. |
| `metric` | `macro_spearman` or `macro_pearson`. |
| `minimum_metric` | Must be strictly exceeded to pass. |
| `parity_atol` | Inclusive maximum absolute error (default `1e-6`). |
| `profile`, `profile_reference` | `custom` (default) or a named profile; see [First task](#first-task-k562-state64--ridge-alpha-100). |

Apollo independently compares `train_ids` with its actual frozen split, fit
membership with the readout, and every binding field with the resolved assets.

### Evidence references

Each evidence reference has this shape:

```json
{ "path": "input.json", "reference_path": "approved/input.json", "format": "json" }
```

- `predictions` and `targets` use `format: npz`; `selection_lock` and `mapper`
  use `json`.
- Both paths resolve from the specification directory and must identify
  separate regular files.
- References must be approved independently before execution, not copied from
  the inputs during admission.
- JSON values, and every NPZ array, key, shape and type, are compared directly.

Size limits:

| Input | Limit |
| --- | --- |
| JSON file | 32 MiB |
| NPZ file and its declared decoded payloads | 1 GiB |
| NPZ array members | 64 |
| NPZ ZIP directory | 1 MiB; ZIP64 central directories and ambiguous NumPy member aliases are rejected |

### Provenance caveat

The specification records provenance supplied by the task owner. Its declared
selection chronology is not proven by a boolean or a file hash. Retain the
original selection record for scientific review; do not reconstruct one after
examining validation performance.

## Evidence formats

**Mapper** — the existing frozen JSON readout export:

- `schema_version: 1`, `unit_id`, `task_package_digest`, `split_digest`,
  `model_spec_digest`, ordered `feature_ids`, ordered `train_candidate_ids`,
  `refit: false`.
- `mappings`: one finite `coefficients` vector and `intercept` per target.
- Its fit membership must exactly match the specification.
- Numeric application reuses `target_scoring.score_arrays`; an independent
  scalar reconstruction checks parity.

**Selection lock** — JSON with `schema_version: 2`, `fit_ids`, `tune_ids`,
`validation_ids`, `partition_seed`, `selection_locked_before_validation: true`,
`mapper` (the full selected mapper values) and `predictions_reference` (the
approved prediction reference path). These values must match the actual
evidence and specification. Additional upstream provenance fields may be kept.

**Predictions** — a non-pickle NumPy NPZ archive:

| Key | Required value |
| --- | --- |
| `candidate_ids` | Ordered validation IDs, never fit/tune/TEST IDs |
| `feature_ids` | Exact ordered feature axis |
| `checkpoint_sha256` | Scalar string, matching the binding |
| `cell_context`, `control_label`, `control_sha256` | Scalar strings, matching the binding |
| `cells` | Finite array `[validation candidates, predicted cells, features]` |
| `controls` | Finite array `[control cells, features]` |

**Targets** — a separate non-pickle NPZ archive with ordered `candidate_ids`,
ordered `target_ids`, scalar `task_package_digest` and `split_digest`, and
finite `values` of shape `[validation candidates, targets]`. It contains no
TEST values.

Keep large matrices and targets in experiment storage, outside Git and outside
agent-visible artifacts.

### Comparison rules

- Formatting, object-key order, and NPZ compression or member order do not
  change evidence values.
- Changed coefficients, axes, populations or numerical cells are rejected.
- Duplicate JSON members, nonfinite values, object arrays, and malformed or
  oversized array headers are rejected before admission.
- Arrays are compared through private temporary NPY files and bounded buffers,
  so both prediction tensors are never in memory at once. Allow temporary disk
  space for two decoded arrays; the files are removed after each comparison.

## First task: K562 STATE64 + Ridge alpha 100

Set `profile: k562-state64-ridge100-v1`. The profile requires:

| Item | Required value |
| --- | --- |
| Task / cell context / control | `replogle_k562_essential_full-seed1`, `k562`, `non-targeting` |
| Features and cells | 2,000 ordered features; 64 predicted cells per validation gene; 64 controls |
| Populations | 686 fit / 229 tune / 229 validation genes, together exactly the TRAIN IDs; partition seed 42 |
| Targets | 50 Hallmarks; target meaning `signed Hallmark mean_diff` |
| Model | The reviewed checkpoint and the frozen `expanded_cells64_strong` Ridge-alpha-100 readout, without affine calibration or refit |
| Pass rule | `macro_spearman` with all 50 correlations defined and the metric **greater than zero**; parity error at most `1e-6`; complete, matching, finite evidence |

`profile_reference` is required and points to the independently approved
version-2 specification for these exact assets:

- The approved specification must omit `profile_reference` (no self or
  recursive approvals).
- The complete scientific specification must match it, and its evidence
  references must point to the approved mapper, predictions, targets and
  selection record.
- References in the approval resolve from its own directory; registered data
  contents are compared, not just relative path strings.
- Missing approval or evidence cannot produce Ready. Do not generate the
  approval from a candidate specification during evaluation.

Scope notes:

- The full run's 502 candidates (332 supported, 170 explicitly unsupported) are
  distinct from the 229 TRAIN-held-out precheck genes. This component does not
  change the full run's candidate-support policy.
- The scientific rule remains subject to reviewer decision. Release
  identifiers alone supply neither validation performance nor a Ready result.

## Saved run

The run directory contains:

| Entry | Content |
| --- | --- |
| `run.json`, `config.json`, `metrics.json` | Run record, normalized config, metrics |
| `evidence/` | Read-only copies of the exact bytes evaluated (mapper, selection record, predictions, targets) |
| `decision.reference.json` | Reference to the published decision, written from its values |
| `decision.json` | The published decision; written last as the commit marker |

- Publication uses the captured payloads and never rereads possibly changed
  source files. JSON files are written atomically.
- The published decision has `publication_status: published`, a unique
  `evaluation_id`, and its `evidence_archive` paths. An evaluated (unpublished)
  Ready object alone cannot admit inference.
- In Python, `save_precheck_run` returns the published decision; retain that
  return value.

## Consume a decision

```python
load_precheck_decision(
    path,
    expected_decision=..., expected_spec=..., expected_binding=...,
    evidence_base=..., archive_base=...,
)
```

The loader:

1. Compares the saved decision with independently approved values.
2. Checks the complete specification, binding and published Ready result.
3. Compares every evidence file with both its approved reference and its frozen
   evaluated copy.

It reads array values for consistency but never applies the mapper, fits a
model or recomputes a metric. `digest` properties remain protocol identifiers
only.

- Retain the whole producer run directory. When relocating a decision, set
  `archive_base` to that original directory; it defaults to the decision's
  parent.
- Apollo also passes `expected_mapper_values`: the actual runtime mapper is
  compared in memory against the already verified payload.

### Apollo bindings

- Per-unit `precheck_spec` and `precheck_decision` bindings use `path` and
  `reference_path`, both with JSON format.
- Point the spec reference at an independently approved copy of the original
  input JSON. The producer's normalized `config.json` can contain extra
  defaulted fields and is not interchangeable with that raw input.
- Apollo captures the consumed decision's actual values in preflight and in the
  prediction lock, then checks the locked copy before grading. A missing or
  mismatched decision invalidates grading instead of producing numerical zeroes.
- The content-aware capture adds `content_version: 1`, `preflight_content`, and
  per-episode `receipt_content` and `scores_content`. Offline imports require an
  independently approved lock reference.
- File references do not freeze later approvals across workflow runs. Use a new
  run ID for an offline `apollo_run` capture; saved scores cannot be reused with
  mutable reference paths.
- Limits for the content-aware capture: 128 MiB serialized lock (shared across
  publication, grading and offline import) and 8 MiB per episode. Ordinary JSON
  references keep their 32 MiB default.
