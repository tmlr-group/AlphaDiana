# Prepared dataset SDK

This package owns reproducible public/private dataset preparation, manifests,
and readers. AIME preparation lives in [math/aime.py](math/aime.py);
`prepare_aime.py` retains the published import and exports the same builder.
Shared contracts, generic tabular preparation and schema versions retain their
established APIs. Existing
`ALPHAAPOLLO_DATA_DIR` and default storage locations remain readable unchanged.

Install `alphadiana[data]` for the SDK. JSON/JSONL operations do not import
datasets or Arrow; Parquet and Hub sources load their dependencies when used.
Importing this package does not load scorer, benchmark, harness, or execution
registries. File hashes use AlphaCore.

If another writer is publishing the same dataset version, a competing
publication raises `alphacore.storage.LeaseBusyError`. Retry once the other
publication finishes. An already published same-spec build remains reusable.
`if_exists="error"` raises `FileExistsError` for an existing build, and only
`if_exists="refresh"` replaces one.

`read_prepared` joins private evaluator fields after checking both file digests.
`read_public_prepared` reads only manifest-verified public rows. Private files
can be absent. This is a data projection, not a filesystem sandbox: callers
must use an independently validated isolation profile for protected evaluation.

The `aime_prepared` benchmark consumes prepared rows, keeps Apollo's
`id → problem_idx → problem_id → source_record_id` priority, preserves the
manifest task UID, and requires integer gold in `[0, 999]`. The separate legacy
`aime` benchmark retains Diana's `problem_idx → id → row index` priority and
its existing `numeric` scorer recipes.

The migrated formal scorer is `integer_answer`, protocol
`apollo.integer_answer.v1`. It retains extraction followed by whole-value
integer equality, including unscoreable `None` verdicts. For example, raw
`0204` normalizes to 204 in the checker, but the legacy full-answer extraction
does not select a bare four-digit line. Explicit `{"answer":"0204"}` is selected.
These policies are preserved, not silently unified with the tolerant `numeric`
scorer. Constructed golden cases live in `tests/unit/benchmarks/test_aime_protocols.py`.

## Dataset families

[DeepResearch dataset preparation](deepresearch/README.md) covers DeepResearch Bench,
DeepResearchGym, DeepConsult, and Deep Search datasets. Import the builders
from the deepresearch package or run the existing AlphaCore preparation commands.

`math` owns independent public `MathTask` records, ALE-Bench archives/public
assets, AlgoTune catalog projection, and the HorizonMath public catalog and
reviewed qualification index. Catalog preparation never imports official task
implementations or online verifiers. Apollo still owns online solver/verifier
execution and Workflow recipe composition. Existing source revisions, content
digests, catalog ordering, and private-field exclusions remain unchanged.

## Domain preparation

The extensions own dataset preparation for [Bio](../../extensions/bio/src/alphadiana_bio/_diana/data_preprocess/bio/README.md)
and simulator catalogs and reconstruction for [robotics](../../extensions/robotics/src/alphadiana_robotics/_diana/data_preprocess/robotics/README.md).
Each exposes its existing `alphadiana.data_preprocess` import path when installed.
The base package owns the shared prepared dataset SDK and [math catalog preparation](math/README.md).

## Bio and formal evaluation

The [Bio evaluation composition](../../extensions/bio/docs/architecture/bio.md) connects a
hash-bound PerturbHD manifest to Diana's existing Runner, direct offline methods
and continuous Recall reports. Prepared data and protected metric semantics
remain owned by the existing packages below.

`bio` owns public task packages, STATE mapping resources, evidence capture,
drug/gene preparation, and the PerturbHD source, reconstruction, freeze, and image
pipeline. Importing public Bio contracts loads their data models only. Generic
STATE binding and receipt validation comes from Core. The bundled STATE recipes
retain their published model/image digests; including a recipe does not mean its
GPU runtime or public assets have been installed or accepted on this machine.

Install `alphadiana[bio]` for local H5AD preparation and training-only calibration.
The [saved readout precheck](../../extensions/bio/docs/benchmarks/bio-state-readout-precheck.md) evaluates
already saved TRAIN-held-out predictions and owns the versioned decision consumed
by Apollo. Loading a decision checks actual approved JSON/NPZ contents and bindings without
recomputing metrics or applying the mapper. Hash-only v1 inputs require migration
to version 2 reference bindings.
The full raw PerturbHD reconstruction requires its recorded scientific runtime
and explicitly available upstream assets. `perturbhd-conformance` preserves the
existing pinned comparison environment; it must be installed independently when
its exact versions conflict with another analysis environment.

`alphadiana.scorer.bio` owns aggregate ranking evaluation, parallel
expression-profile prediction grading (`bio_profile_pred`), and protected
test-once budgets. `alphadiana.data_preprocess.bio.profile` owns the pinned
5-dataset source registry (`replogle_k562_essential`, `replogle_rpe1_essential`,
`nadig_hepg2`, `nadig_jurkat`, and `norman_k562`), `verify_profile_dataset_source`
(verifying raw `.h5ad` or `norman.zip` byte sizes and SHA-256 digests on single
`O_NOFOLLOW` file descriptors, plus both the zipped `perturb_processed.h5ad`
stream and the extracted `.h5ad` file against `inner_h5ad_sha256`, recording
`extracted_h5ad_verified=True`), fixed-seed single-gene splits matching
`cell-gears==0.1.2` (`seed=42`, with Norman double perturbations retained in
`combinatorial_perturbation_ids` for future combinatorial splits), split
generation receipts (requiring all 5 datasets at fixed `PROFILE_DEFAULT_SEEDS`
with observed `ProfileSourceVerification` — including `extracted_h5ad_verified=True`
for archive sources — bound onto each split manifest), `cell_mean` and
`train_mean` baselines, and protected profile evaluator image bindings; see
[Bio Expression-Profile Prediction](../../extensions/bio/docs/benchmarks/bio-profile-prediction.md).
Importing public profile contracts (`ProfileTaskPackage`,
`ProfileEvaluatorBinding`, `ProfileSourceRegistry`) loads Pydantic data models
only without requiring `numpy` or `scipy`.
Existing PerturbHD ranking task artifacts (`perturbhd/json/*`,
`public_mappings/*`) and digests remain untouched. `alphadiana.scorer.formal`
resolves prepared answer grader IDs, with
`alphadiana.scorer.math` implementing formal mathematical policies. These retain
separate protocol identities from Diana's existing `numeric` and `exact_match`
scorers and Apollo's online voting policies. Validating a public task DTO does not
establish isolation from private label files; protected evaluation requires the
separately validated evaluator runtime.

### Evaluating prepared text datasets

Use benchmark `prepared` with `dataset_name`, `dataset_version`, `root`, and an
optional `split`, plus scorer `prepared_answer`. The input defaults to the public
`statement`; select `input_field: prompt` explicitly to use a prepared prompt.
The private row chooses the formal `exact_match`, `integer_answer`, or
`math_expression` policy, whose explicit version is retained in score metadata.
Symbolic evaluation requires the `math` extra and uses
`apollo.math_expression.v2`. Recorded policy versions cannot silently change on
replay. `environment_success` requires the owning environment integration and is
refused before this text benchmark starts an agent.

### Robotics diagnostic budgets

`robotics.prepare_robodojo.prepare(extra_episode_steps=1000, ...)` explicitly
adds steps to each pinned panel60 task's native horizon. The default is zero;
omitting the option preserves existing task IDs and payloads. An extension has
distinct prepared task IDs and manifest options, while the native panel and
layout fingerprints remain unchanged. Use a separate dataset directory or
version. Apollo must consume the matching extended budgets; preparation alone
does not prove native execution. The fixed memory comparison rejects extensions.

## Shared root modules

| Entry | Responsibility |
| --- | --- |
| [core.py](core.py) | Prepared row and manifest contracts, normalization and publication. |
| [io.py](io.py) | Source loading, manifest reads, digest verification and dataset reuse. |
| [csv_records.py](csv_records.py) | Strict CSV parsing shared by local-source builders. |
| [prepare_custom_data.py](prepare_custom_data.py) | Generic user-supplied column mappings across dataset domains. |
| [flashinfer.py](flashinfer.py) | CPU-only FlashInfer source inventory without evaluation imports. |
| [command_api.py](command_api.py) | Stable builder keys resolved to canonical domain modules. |

These shared or single-domain modules need no additional grouping layer.

## Preparation contract

- Dataset preparation is usable independently of evaluation registries and native agent runtimes.
- The owning preparer binds declared sources, row identities, splits, and public/private projections before evaluation.
- Keep source provenance and prepared schema identities stable; change them through the existing preparation entry point.
- For an executable SDK example, see [AIME preparation and evaluation](../../docs/benchmarks/aime.md#run-from-a-prepared-dataset-manifest).

## Verification

Use [tests for this capability](../../tests/unit/data_preprocess/README.md) to select affected tests.

Parent guide: [Package ownership](../README.md).
