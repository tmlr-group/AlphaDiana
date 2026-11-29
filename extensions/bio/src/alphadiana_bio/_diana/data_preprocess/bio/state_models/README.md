# STATE model binding inventory

This directory contains one reviewed model/runtime binding YAML per runnable
STATE model.  A binding is trusted coordinator input; it is never exposed as an
Agent-callable model selector or checkpoint path.

## Digest definitions

- `checkpoint_sha256`: raw SHA-256 of `checkpoints/best.ckpt`.
- `configuration_digest`: raw SHA-256 of the reviewed `config.yaml`.
- `state_revision`: the full upstream `ArcInstitute/state` Git commit used by
  the pinned `arc-state` release. It is deliberately distinct from the
  checkpoint digest.
- `public_mapping_digest`: canonical SHA-256 of a resolvable mapping in
  `../public_mappings/sha256-<digest>.json`. Each mapping records the immutable
  public source URL/revision and file hashes, ordered model axes, input type,
  and context-qualified train/validation/test perturbation membership.
- `perturbation_axis_digest`: SHA-256 of the ordered perturbation keys loaded
  from the reviewed `pert_onehot_map.pt`, encoded as a compact JSON array
  (`json.dumps(keys, separators=(",", ":"), ensure_ascii=False)`) - the
  canonical encoding for every published binding.
- `gene_axis_digest`: SHA-256 of the ordered `gene_names` embedded in the
  reviewed model's `var_dims.pkl`, encoded with the same compact JSON array
  convention.
- `image_reference`: digest-pinned OCI reference recorded in the reviewed runtime binding.

The loader computes `model_spec_digest` from the complete canonical model spec
and requires the runtime binding to reference that digest exactly.

## Current inventory

Eight reviewed model/runtime bindings (fewshot/zero-shot x k562/rpe1/hepg2/jurkat):

- `state-fewshot-k562.yaml`
- `state-fewshot-rpe1.yaml`
- `state-fewshot-hepg2.yaml`
- `state-fewshot-jurkat.yaml`
- `state-zeroshot-k562.yaml`
- `state-zeroshot-rpe1.yaml`
- `state-zeroshot-hepg2.yaml`
- `state-zeroshot-jurkat.yaml`

All eight public mappings resolve to `State-Replogle-Filtered` revision
`d790193bb2c93726541a75ca3fa873a92ed44da5`. The bindings share seed `42`,
the 2,024-entry perturbation axis, the 2,000-entry gene identity axis,
`arc_state_version 0.11.1`, upstream STATE revision
`cc22e694f9d16b2a817fc91d115d58650b69c745`, and the
`non-commercial-research-only` license disposition.

## Required runtime assets

The checked-in bindings identify reviewed assets; this checkout does not include
their original digest-generation, A100 image-build, or image-export scripts.
Execution requires the externally supplied checkpoint, configuration, ordered
axes, public mapping, and digest-pinned STATE runtime image named by the binding.

`alphacore.environments.bio.state_model.load_state_model_binding` verifies the
model specification and runtime binding; `prepare_gene_discovery.py` calls it,
checks the checkpoint hash, and checks the released `eval_best.ckpt` H5AD files
against [`../state_release_pins/`](../state_release_pins/README.md). Confirm the
declared checkpoint/configuration hashes, STATE version/revision, model-spec
digest, and context/mode before selecting an image. An inventory YAML alone
does not reproduce or build these external assets.

## Domain contract and usage

- Trusted coordinator bindings record checkpoint, configuration, axis, runtime, and license identities.
- They are not agent-selectable checkpoint paths. Preserve the exact reproducibility and license dispositions documented above.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md).

Parent guide: [Bio data preparation](../README.md).
