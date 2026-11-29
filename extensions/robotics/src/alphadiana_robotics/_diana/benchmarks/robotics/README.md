# Native robotics task catalogs

This package registers the native robotics benchmarks and loads their task
catalogs on CPU. Registration imports no simulator or policy; catalog loading
uses prepared resources and the CPU-only protocol helpers. Configuration and
execution are described in
[docs/benchmarks/robotics.md](../../../../../docs/benchmarks/robotics.md).

| Module | Registers | Source of tasks |
| --- | --- | --- |
| `benchmark.py` | `libero`, `liberopro`, `robocasa` (and imports `robodojo.py`) | Packaged catalog snapshots |
| `robodojo.py` | `robodojo` | A frozen prepared native panel |

Simulator and policy execution belong to the selected harness.

## Tasks and streams

- Task IDs include the seed, the episode number, and for RoboCasa the scene
  split.
- A task's episodes form one task stream that a single worker runs in order.
- A catalog task name is not a policy prompt: the worker reads the LIBERO-Pro
  instruction from the task's BDDL file and the RoboCasa instruction from the
  reset observation.
- LIBERO uses the 130-task prepared snapshot. LIBERO-Pro has 10 tasks per cell;
  the unpublished `*_env` perturbations are excluded. RoboCasa has 18 atomic
  seen, 16 composite seen and 16 composite unseen tasks. Task identities, order
  and RoboCasa horizons match the upstream catalogs.
- LIBERO and RoboDojo select Apollo's native parallel execution through
  `direct_vla` and `apollo_config`; see
  [Direct VLA through Apollo](../../../../../../../docs/harnesses/direct-vla-native-harness.md).

## RoboDojo panels

`robodojo.py` loads a frozen prepared native panel, checks its row/sidecar
identities, and selects fresh cases under the declared panel protocol. Optional
preparation packages are loaded only when reading that dataset; no simulator or
policy package is imported.

| Panel | Selection |
| --- | --- |
| Panel60, Memory60 (diagnostic) | The same case generators as preparation, by task group; preserves variant, layout group, slot, reset seed and policy seed |
| Fast10, Fast5×50 | The verified prepared-panel route and its native layout stream |
| Official (explicit `panel="official"`) | All 42 RoboDojo tasks, 2,100 rollout slots per layout group |

- RoboDojo records retain native partial scores and the actual layout selected
  after native skips.
- **Official panel.** Generalization tasks use 25 standard and 25 randomized
  slots; the other tasks use 50 standard slots. Prepare the dataset with
  `prepare_robodojo.prepare(..., official_full=True,
  dataset_name="robodojo_official")` and use Apollo's
  `robodojo/official_v1.yaml` profile through the same native harness entry and
  `native_episode` scorer.
- Layout group `seed=0` is separate from the model's training-seed checkpoint.
- The official report averages the five dimension means and excludes native
  support-arm instability from the denominator; report runtime errors and
  missing episodes separately.

See the
[Apollo integration](../../../../../../../alphadiana/integrations/apollo/README.md#robodojo-native-cases)
for the paired Direct/Agent execution and evidence-scoring contracts.

## Sources and licensing

The canonical catalogs, their producer and their upstream revision/digest
sidecars live under `alphadiana/data_preprocess/robotics/snapshots`.
`benchmark.py` reads those resources directly, without importing preparation or
simulator code.

- [LIBERO-Pro catalog](../../data_preprocess/robotics/snapshots/liberopro_task_catalog.jsonl)
- [RoboCasa365 target50 catalog](../../data_preprocess/robotics/snapshots/robocasa365_target50.jsonl)
- AlphaApollo LIBERO backend: `alphaapollo/domains/robotics/runtime/backends/libero/runtime.py`
- [Upstream provenance](../../data_preprocess/robotics/UPSTREAM.md)

Integrity bindings:

- `liberopro_assets.jsonl` gives each LIBERO-Pro catalog task the SHA-256 of the
  BDDL and initial-state file that LIBERO-Pro `13613f0c` loads from the
  published assets (Hugging Face `zhouxueyang/LIBERO-Pro` at `c86fc3b8`). The
  Direct VLA worker refuses a runtime whose task files differ. The standard
  LIBERO catalog defines its own tasks.
- The
  [legacy RoboCasa snapshot](../../data_preprocess/robotics/snapshots/robocasa365_target50_issue613.jsonl)
  has the same task rows as the current RoboCasa snapshot. Its
  [sidecar](../../data_preprocess/robotics/snapshots/robocasa365_target50_issue613.meta.json)
  binds those rows to the older RoboCasa revision; the runtime selects the
  snapshot by the revision in its sidecar.
- Tests freeze the complete benchmark and public task projections.

Licensing:

- The catalogs are derived from AlphaApollo, which is distributed under
  Apache-2.0, also provided in this repository's root `LICENSE`. Relevant source
  attribution: Copyright 2025–2026 Hong Kong Baptist University (HKBU), Hong
  Kong and TMLR Group.
- These catalogs contain derived task metadata, not demonstrations, initial
  states, model weights or simulator assets.
- The separately provisioned [LIBERO-Pro](https://github.com/Zxy-MLlab/LIBERO-PRO)
  and [RoboCasa](https://github.com/robocasa/robocasa) code and assets retain
  their own upstream terms; the catalog license does not grant rights to those
  assets.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/benchmarks/test_robotics_catalog_authority.py).

Parent guide: [Robotics benchmark providers](../README.md).
