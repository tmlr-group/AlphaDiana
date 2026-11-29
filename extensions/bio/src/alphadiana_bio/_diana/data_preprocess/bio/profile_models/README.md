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
3. **Train-only loader** (`loader.py`): reads the perturbation labels, `var/gene_name`,
   and selected train/control rows of `/X` directly through HDF5. It avoids
   ancillary matrices and held-out rows, rejects requested val/test/combinatorial
   perturbation IDs, and computes `train_data_digest`.

## Digest conventions

- `model_spec_digest`: SHA-256 of the compact, key-sorted UTF-8 JSON encoding
  of `ProfileModelSpec.model_dump(mode="json")`, formatted as `sha256:<hex>`.
- `gene_axis_digest`: SHA-256 of the compact UTF-8 JSON array of ordered
  evaluation gene names (matching `../state_models/README.md`).
- `gene_embedding_digest`: [`_compute_gene_embedding_digest`](../profile/linear_baseline.py)
  first hashes contiguous little-endian float64 embedding bytes into
  `embeddings_sha256`. It then hashes canonical JSON containing schema/method,
  `n_components`, `include_control`, embedding-axis identity, ordered training
  perturbation IDs, and that byte digest. Present `train_data_digest`,
  `split_manifest_digest`, and `embedding_data_digest` fields also enter the payload.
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
| [`cpa-norman_k562.yaml`](cpa-norman_k562.yaml) | Recorded `cpa` model specification and runtime binding for `norman_k562`; external assets are required. |
| [`cpa.py`](cpa.py) | Item 5 CPA (genetic) adapter using train-only PCA gene embeddings ``E[gene]``. |
| [`linear-additive-nadig_hepg2.yaml`](linear-additive-nadig_hepg2.yaml) | Recorded `linear_additive` model specification and runtime binding for `nadig_hepg2`; external assets are required. |
| [`linear-additive-nadig_jurkat.yaml`](linear-additive-nadig_jurkat.yaml) | Recorded `linear_additive` model specification and runtime binding for `nadig_jurkat`; external assets are required. |
| [`linear-additive-norman_k562.yaml`](linear-additive-norman_k562.yaml) | Recorded `linear_additive` model specification and runtime binding for `norman_k562`; external assets are required. |
| [`linear-additive-replogle_k562_essential.yaml`](linear-additive-replogle_k562_essential.yaml) | Recorded `linear_additive` model specification and runtime binding for `replogle_k562_essential`; external assets are required. |
| [`linear-additive-replogle_rpe1_essential.yaml`](linear-additive-replogle_rpe1_essential.yaml) | Recorded `linear_additive` model specification and runtime binding for `replogle_rpe1_essential`; external assets are required. |
| [`loader.py`](loader.py) | Train-only H5AD and in-memory loader with strict split anti-leakage guards. |
| [`protocol.py`](protocol.py) | Protocol and reference dummy predictor for Bio expression-profile models. |
| [`scgen-latent-mean-shift-norman_k562.yaml`](scgen-latent-mean-shift-norman_k562.yaml) | Recorded `scgen` model specification and runtime binding for `norman_k562`; external assets are required. |
| [`scgen.py`](scgen.py) | Item 4: scGen adapter (``scgen-latent-mean-shift``) for bio_profile_pred. |
| [`spec.py`](spec.py) | Strict Pydantic model specification and canonical digest for profile predictors. |

## Domain contract and usage

- `spec.py` binds identities; `protocol.py` defines exchange contracts; `loader.py` admits train-only model inputs.
- CPA and scGen adapters retain the existing digest and data-access contracts documented above.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Bio data preparation](../README.md).
