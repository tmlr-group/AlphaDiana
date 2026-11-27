# Bio expression-profile model specifications (`profile_models`)

This directory mirrors `../state_models/` for the `bio_profile_pred` track.
It provides:

1. **`ProfileModelSpec`** (`spec.py`): strict (`extra="forbid"`, frozen) Pydantic
   specification recording model identity, upstream package/version/commit,
   full hyperparameters, `training_seed`, `split_manifest_digest`,
   `gene_axis_digest`, optional `gene_embedding_digest`, `train_data_digest`,
   `evaluator_contract_digest`, `license_disposition`, and `compute`.
2. **`ProfilePredictor`** (`protocol.py`): minimal `fit(train_data, spec)` /
   `predict(perturbation_ids) -> dict[str, np.ndarray]` protocol, plus
   `TrainMeanDummyPredictor` for end-to-end verification.
3. **Train-only loader** (`loader.py`): reads `.h5ad` datasets using backed
   row indexing to load only cells from `manifest.perturbations_for("train")`
   plus the exact control set used by the protected bundle builder, refuses any
   val/test/combinatorial perturbation ID, and computes `train_data_digest`.

## Digest conventions

- `model_spec_digest`: SHA-256 of the compact, key-sorted UTF-8 JSON encoding
  of `ProfileModelSpec.model_dump(mode="json")`, formatted as `sha256:<hex>`.
- `gene_axis_digest`: SHA-256 of the compact UTF-8 JSON array of ordered
  evaluation gene names (matching `../state_models/README.md`).
- `gene_embedding_digest`: canonical SHA-256 over the train-only PCA embedding
  metadata (method, `n_components`, `include_control`, raw embedding gene-axis
  digest, sorted training perturbation IDs) and raw little-endian float64
  embedding bytes.
- `train_data_digest`: canonical SHA-256 over the manifest digest, gene-axis
  digest, control token, selected train perturbation IDs, cell counts, exact
  surviving row indices, and expression matrix hashes. Any change in cell or
  perturbation selection changes `train_data_digest`.
- `evaluator_contract_digest`: pinned task contract digest
  (`sha256:94c030a4156d74dc8ce6d80023ab92560136ad9b7a88d1a75ba86462f2a13486`
  for `top_k_de=20`, `de_selection_method="ttest"`, `de_exclude_dropouts=False`,
  `des_status="deferred"`).

## Spec inventory

Reviewed model spec YAML files are placed in this directory as
`<family>-<dataset_id>.yaml` (for example, `linear-additive-norman_k562.yaml`).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`cpa-norman_k562.yaml`](cpa-norman_k562.yaml) | YAML configuration for cpa-norman k562. |
| [`cpa.py`](cpa.py) | Item 5 CPA (genetic) adapter using train-only PCA gene embeddings ``E[gene]``. |
| [`linear-additive-nadig_hepg2.yaml`](linear-additive-nadig_hepg2.yaml) | YAML configuration for linear-additive-nadig hepg2. |
| [`linear-additive-nadig_jurkat.yaml`](linear-additive-nadig_jurkat.yaml) | YAML configuration for linear-additive-nadig jurkat. |
| [`linear-additive-norman_k562.yaml`](linear-additive-norman_k562.yaml) | YAML configuration for linear-additive-norman k562. |
| [`linear-additive-replogle_k562_essential.yaml`](linear-additive-replogle_k562_essential.yaml) | YAML configuration for linear-additive-replogle k562 essential. |
| [`linear-additive-replogle_rpe1_essential.yaml`](linear-additive-replogle_rpe1_essential.yaml) | YAML configuration for linear-additive-replogle rpe1 essential. |
| [`loader.py`](loader.py) | Train-only H5AD and in-memory loader with strict split anti-leakage guards. |
| [`protocol.py`](protocol.py) | Protocol and reference dummy predictor for Bio expression-profile models. |
| [`scgen-latent-mean-shift-norman_k562.yaml`](scgen-latent-mean-shift-norman_k562.yaml) | YAML configuration for scgen-latent-mean-shift-norman k562. |
| [`scgen.py`](scgen.py) | Item 4: scGen adapter (``scgen-latent-mean-shift``) for bio_profile_pred. |
| [`spec.py`](spec.py) | Strict Pydantic model specification and canonical digest for profile predictors. |

## Domain contract and usage

- `spec.py` binds identities; `protocol.py` defines exchange contracts; `loader.py` admits train-only model inputs.
- CPA and scGen adapters retain the existing digest and data-access contracts documented above.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio data preparation](../README.md).
