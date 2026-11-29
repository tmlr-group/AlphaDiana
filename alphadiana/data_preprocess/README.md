# Prepared dataset SDK

This package owns reproducible public/private dataset preparation, manifests,
and readers. Install `alphadiana[data]` for the SDK. For an executable example,
see [AIME preparation and evaluation](../../docs/benchmarks/aime.md#run-from-a-prepared-dataset-manifest).

## Dependencies and imports

- JSON/JSONL operations do not import `datasets` or Arrow; Parquet and Hub
  sources load their dependencies only when used.
- Importing this package does not load scorer, benchmark, harness, or execution
  registries. File hashes use AlphaCore.
- Shared contracts, generic tabular preparation and schema versions keep their
  established APIs. `ALPHAAPOLLO_DATA_DIR` and the default storage locations
  remain readable unchanged.
- AIME preparation lives in [math/aime.py](math/aime.py); `prepare_aime.py` keeps
  the published import and exports the same builder.

## Publishing and reading

| Situation | Behaviour |
| --- | --- |
| Another writer is publishing the same dataset version | Raises `alphacore.storage.LeaseBusyError`; retry once that publication finishes. |
| Same-spec build already published | Reused. |
| `if_exists="error"` and a build exists | Raises `FileExistsError`. |
| `if_exists="refresh"` | The only option that replaces an existing build. |

- `read_prepared` joins private evaluator fields after checking both file
  digests.
- `read_public_prepared` reads only manifest-verified public rows; private files
  may be absent.
- This is a data projection, not a filesystem sandbox. Protected evaluation must
  use an independently validated isolation profile.

## Evaluating prepared text datasets

Use benchmark `prepared` with `dataset_name`, `dataset_version`, `root`, and an
optional `split`, plus scorer `prepared_answer`.

- The input defaults to the public `statement`; set `input_field: prompt` to use
  a prepared prompt.
- The private row chooses the formal `exact_match`, `integer_answer`, or
  `math_expression` policy. Its explicit version is kept in score metadata, and
  recorded policy versions cannot silently change on replay.
- Symbolic evaluation requires the `math` extra and uses
  `apollo.math_expression.v2`.
- `environment_success` requires the owning environment integration and is
  refused before this text benchmark starts an agent.

`alphadiana.scorer.formal` resolves prepared answer grader IDs, and
`alphadiana.scorer.math` implements the formal mathematical policies. They keep
protocol identities separate from Diana's `numeric` and `exact_match` scorers
and Apollo's online voting policies.

## AIME benchmarks and the `integer_answer` scorer

| Benchmark | Row identity priority | Scoring |
| --- | --- | --- |
| `aime_prepared` | Apollo's `id → problem_idx → problem_id → source_record_id`; keeps the manifest task UID | Requires integer gold in `[0, 999]` |
| `aime` (legacy) | Diana's `problem_idx → id → row index` | Existing `numeric` scorer recipes |

The formal scorer is `integer_answer`, protocol `apollo.integer_answer.v1`:
extraction followed by whole-value integer equality, including unscoreable `None`
verdicts. For example, raw `0204` normalizes to 204 in the checker, but the
full-answer extraction does not select a bare four-digit line, while an explicit
`{"answer":"0204"}` is selected. These policies are deliberately not unified with
the tolerant `numeric` scorer. Constructed golden cases live in
`tests/unit/benchmarks/test_aime_protocols.py`.

## Dataset families

| Family | Owner | Notes |
| --- | --- | --- |
| [Math](math/README.md) | `math` | Independent public `MathTask` records, ALE-Bench archives/public assets, AlgoTune catalog projection, and the HorizonMath public catalog and reviewed qualification index. |
| [DeepResearch](deepresearch/README.md) | `deepresearch` | DeepResearch Bench, DeepResearchGym, DeepConsult, and Deep Search. Import the builders from the package or run the AlphaCore preparation commands. |
| [Bio](../../extensions/bio/src/alphadiana_bio/_diana/data_preprocess/bio/README.md) | Bio extension | See [Bio preparation](#bio-preparation). |
| [Robotics](../../extensions/robotics/src/alphadiana_robotics/_diana/data_preprocess/robotics/README.md) | Robotics extension | Simulator catalogs and reconstruction; see [Robotics diagnostic budgets](#robotics-diagnostic-budgets). |

- Math catalog preparation never imports official task implementations or online
  verifiers. Apollo owns online solver/verifier execution and Workflow recipe
  composition. Source revisions, content digests, catalog ordering, and
  private-field exclusions are unchanged.
- Each extension exposes its `alphadiana.data_preprocess` import path when
  installed. The base package owns the shared SDK and math catalog preparation.

### Bio preparation

Install `alphadiana[bio]` for local H5AD preparation and training-only
calibration. The [Bio evaluation composition](../../extensions/bio/docs/architecture/bio.md)
connects a hash-bound PerturbHD manifest to Diana's Runner, direct offline
methods and continuous Recall reports.

- `bio` owns public task packages, STATE mapping resources, evidence capture,
  drug/gene preparation, and the PerturbHD source, reconstruction, freeze, and
  image pipeline. Importing public Bio contracts loads their data models only.
- Generic STATE binding and receipt validation come from Core. Bundled STATE
  recipes keep their published model/image digests; including a recipe does not
  mean its GPU runtime or public assets are installed or accepted on this
  machine.
- The [saved readout precheck](../../extensions/bio/docs/benchmarks/bio-state-readout-precheck.md)
  evaluates saved TRAIN-held-out predictions and owns the versioned decision
  consumed by Apollo. Loading a decision checks the approved JSON/NPZ contents
  and bindings without recomputing metrics or applying the mapper. Hash-only v1
  inputs require migration to version 2 reference bindings.
- The full raw PerturbHD reconstruction requires its recorded scientific runtime
  and explicitly available upstream assets. `perturbhd-conformance` keeps the
  pinned comparison environment; install it separately when its exact versions
  conflict with another analysis environment.
- `alphadiana.scorer.bio` owns aggregate ranking evaluation, expression-profile
  prediction grading (`bio_profile_pred`), and protected test-once budgets.
- `alphadiana.data_preprocess.bio.profile` owns the pinned five-dataset source
  registry (`replogle_k562_essential`, `replogle_rpe1_essential`, `nadig_hepg2`,
  `nadig_jurkat`, `norman_k562`), source verification, fixed-seed single-gene
  splits matching `cell-gears==0.1.2`, split generation receipts, the
  `cell_mean` and `train_mean` baselines, and protected evaluator image bindings.
  Importing its public contracts (`ProfileTaskPackage`, `ProfileEvaluatorBinding`,
  `ProfileSourceRegistry`) loads Pydantic models only, without `numpy` or
  `scipy`. Verification, split and receipt rules are specified in
  [Bio Expression-Profile Prediction](../../extensions/bio/docs/benchmarks/bio-profile-prediction.md).
- Existing PerturbHD ranking task artifacts (`perturbhd/json/*`,
  `public_mappings/*`) and digests are unchanged.
- Validating a public task DTO does not establish isolation from private label
  files; protected evaluation requires the separately validated evaluator
  runtime.

### Robotics diagnostic budgets

`robotics.prepare_robodojo.prepare(extra_episode_steps=1000, ...)` adds steps to
each pinned panel60 task's native horizon.

- The default is zero; omitting the option keeps existing task IDs and payloads.
- An extension produces distinct prepared task IDs and manifest options; native
  panel and layout fingerprints are unchanged. Use a separate dataset directory
  or version.
- Apollo must consume the matching extended budgets. Preparation alone does not
  prove native execution.
- The fixed memory comparison rejects extensions.

## Shared root modules

| Entry | Responsibility |
| --- | --- |
| [core.py](core.py) | Prepared row and manifest contracts, normalization and publication. |
| [io.py](io.py) | Source loading, manifest reads, digest verification and dataset reuse. |
| [csv_records.py](csv_records.py) | Strict CSV parsing shared by local-source builders. |
| [prepare_custom_data.py](prepare_custom_data.py) | Generic user-supplied column mappings across dataset domains. |
| [flashinfer.py](flashinfer.py) | CPU-only FlashInfer source inventory without evaluation imports. |
| [command_api.py](command_api.py) | Stable builder keys resolved to canonical domain modules. |

## Preparation contract

- Dataset preparation is usable independently of evaluation registries and
  native agent runtimes.
- The owning preparer binds declared sources, row identities, splits, and
  public/private projections before evaluation.
- Keep source provenance and prepared schema identities stable; change them
  through the existing preparation entry point.

## Verification

Use [tests for this capability](../../tests/unit/data_preprocess/README.md) to select affected tests.

Parent guide: [Package ownership](../README.md).
