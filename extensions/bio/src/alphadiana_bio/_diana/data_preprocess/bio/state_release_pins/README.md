# STATE release-file pins

Reviewed SHA-256 digests for the published Arc STATE release files that Gene
Discovery preparation reads besides the checkpoint.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`state-release-pins.json`](state-release-pins.json) | One entry per reviewed STATE model: model id, checkpoint SHA-256, Hugging Face repository/revision/path, and the SHA-256 of `eval_best.ckpt/adata_pred.h5ad` and `eval_best.ckpt/adata_real.h5ad`. |

## Domain contract and usage

- `state_mapping.load_state_release_pins` validates this file with a strict
  schema and selects the entry whose model id and checkpoint SHA-256 both equal
  the bound `StateModelSpec`. A different checkpoint never reuses another
  model's pins; a model without pins fails preparation.
- `prepare_gene_discovery_inputs` always verifies `adata_real.h5ad` (it supplies
  basal controls) and verifies `adata_pred.h5ad` whenever calibration requires it.
- The pins live here rather than in `StateModelSpec` or the public mappings
  because both are content-addressed by digests pinned in reviewed bindings.
- All eight entries come from `arcinstitute/ST-HVG-Replogle` revision
  `bb6a9562cbbf1fd152df14cc53b4cc7517c77175`; each digest is the Git LFS
  SHA-256 object id at that revision, and each `checkpoint_sha256` equals both
  the release `checkpoints/best.ckpt` object id and the reviewed binding in
  [`../state_models/`](../state_models/README.md).
- Pickled release files such as `var_dims.pkl` are never loaded.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Bio data preparation](../README.md).
