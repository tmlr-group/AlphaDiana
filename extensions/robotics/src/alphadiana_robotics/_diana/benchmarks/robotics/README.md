# Native robotics task catalogs

`benchmark.py` registers `libero`, `liberopro`, `robocasa` and `robodojo`.
Registration imports no simulator or policy. Catalog loading uses prepared
resources and the existing CPU-only protocol helpers. Configuration and execution are described in
[docs/benchmarks/robotics.md](../../../../../docs/benchmarks/robotics.md).

`robodojo.py` registers `robodojo`: it loads a frozen prepared native panel,
checks its row/sidecar identities and selects one fresh layout-zero case per
task in its evaluation group. Optional preparation packages are loaded only
when reading that dataset; no simulator or policy package is imported. See the
[Apollo integration](../../../../../../../alphadiana/integrations/apollo/README.md#robodojo-native-cases)
for the paired Direct/Agent execution and evidence-scoring contracts.

Task IDs include the seed, the episode number, and for RoboCasa the scene split.
A task's episodes form one task stream that a single worker runs in order. A
catalog task name is not a policy prompt: the worker reads the LIBERO-Pro
instruction from the task's BDDL file and the RoboCasa instruction from the
reset observation.

LIBERO uses the existing 130-task prepared snapshot. RoboDojo uses the same
Panel60 and Memory60 case generators as preparation, preserving variant, layout
group, slot, reset seed and policy seed. Both select Apollo's native parallel
execution through `direct_vla` and `apollo_config`. RoboDojo records retain
native partial scores and the actual layout selected after native skips.

The explicit `panel="official"` selection covers all 42 RoboDojo tasks and 2,100
rollout slots per layout group. Generalization tasks use 25 standard and 25
randomized slots; the other tasks use 50 standard slots. Prepare the corresponding
dataset with `prepare_robodojo.prepare(..., official_full=True,
dataset_name="robodojo_official")` and use Apollo's `robodojo/official_v1.yaml`
profile through the same native harness entry and `native_episode` scorer.
Layout group `seed=0` is separate from the model's training-seed checkpoint.
The official report averages the five dimension means and excludes native
support-arm instability from the denominator; report runtime errors and missing
episodes separately. Panel60 and Memory60 remain diagnostic selections.

## Sources and licensing

The two JSONL catalogs were originally copied from AlphaApollo `main`, retrieved
on 2026-10-22. Their canonical producer and packaged authority now live under
`alphadiana/data_preprocess/robotics/snapshots`, with the existing upstream
revision/digest sidecars. `benchmark.py` reads those resources without importing
preparation or simulator code. The two files in this directory remain generated,
byte-identical compatibility views for existing resource readers; they are not
independently editable task definitions. Current catalog and runtime references
are listed below.

- [LIBERO-Pro catalog](../../data_preprocess/robotics/snapshots/liberopro_task_catalog.jsonl)
- [RoboCasa365 target50 catalog](../../data_preprocess/robotics/snapshots/robocasa365_target50.jsonl)
- [AlphaApollo LIBERO backend](https://github.com/tmlr-group/AlphaApollo/blob/402fc3d9c667d226b730bf82551bfeb9ca1eace0/alphaapollo/domains/robotics/runtime/backends/libero/runtime.py)
- [Upstream provenance](../../data_preprocess/robotics/UPSTREAM.md)

Task identities, order, and RoboCasa horizons are unchanged. LIBERO-Pro has 10
tasks per cell; the unpublished `*_env` perturbations are excluded. RoboCasa has
18 atomic seen, 16 composite seen, and 16 composite unseen tasks.

After regenerating canonical snapshots through their existing pinned-source
producers, refresh or check the compatibility views explicitly from the source
checkout:

```python
from pathlib import Path
from alphadiana.benchmarks.robotics._catalogs import sync_legacy_views

views = Path("extensions/robotics/src/alphadiana_robotics/_diana/benchmarks/robotics")
sync_legacy_views(views)  # Writes only the two named compatibility catalogs.
sync_legacy_views(views, check=True)
```

Tests compare both packaged paths and freeze complete benchmark/public task
projections. `liberopro_assets.jsonl` binds the assets for LIBERO-Pro and the
standard LIBERO catalog defines its own tasks. The [issue-613 RoboCasa snapshot](../../data_preprocess/robotics/snapshots/robocasa365_target50_issue613.jsonl)
has the same task rows as the current RoboCasa snapshot. Its
[sidecar](../../data_preprocess/robotics/snapshots/robocasa365_target50_issue613.meta.json)
binds those rows to the older RoboCasa revision. The runtime selects the
snapshot by the revision in its sidecar.

`liberopro_assets.jsonl` gives each LIBERO-Pro catalog task the SHA-256 of the
BDDL and initial-state file that LIBERO-Pro `13613f0c` loads from the published
assets (Hugging Face `zhouxueyang/LIBERO-Pro` at `c86fc3b8`). The Direct VLA
worker refuses a runtime whose task files differ.

AlphaApollo is distributed under Apache-2.0, also provided in this repository's
root `LICENSE`. Relevant source attribution: Copyright 2025–2026 Hong Kong
Baptist University (cluster), Hong Kong and TMLR Group. These catalogs contain
derived task metadata, not demonstrations, initial states, model weights, or
simulator assets. The separately provisioned [LIBERO-Pro](https://github.com/Zxy-MLlab/LIBERO-PRO)
and [RoboCasa](https://github.com/robocasa/robocasa) code and assets retain their
own upstream terms; the catalog license does not grant rights to those assets.

Native parallel execution is described in [Direct VLA through Apollo](../../../../../../../docs/migrations/direct-vla-native-harness.md).
