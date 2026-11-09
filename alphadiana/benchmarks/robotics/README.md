# Native robotics task catalogs

`benchmark.py` registers `liberopro` and `robocasa`. Loading a catalog uses
only the standard library: it downloads no assets and imports no simulator or
policy package. Configuration and execution are described in
[docs/benchmarks/robotics.md](../../../docs/benchmarks/robotics.md).

`robodojo.py` registers `robodojo`: it loads a frozen prepared native panel,
checks its row/sidecar identities and selects one fresh layout-zero case per
task in its evaluation group. Optional preparation packages are loaded only
when reading that dataset; no simulator or policy package is imported. See the
[Apollo integration](../../integrations/apollo/README.md#robodojo-native-cases)
for the paired Direct/Agent execution and evidence-scoring contracts.

Task IDs include the seed, the episode number, and for RoboCasa the scene split.
A task's episodes form one task stream that a single worker runs in order. A
catalog task name is not a policy prompt: the worker reads the LIBERO-Pro
instruction from the task's BDDL file and the RoboCasa instruction from the
reset observation.

## Sources and licensing

The two JSONL catalogs were originally copied from AlphaApollo `main`, retrieved
on 2026-10-22. Their canonical producer and packaged authority now live under
`alphadiana/data_preprocess/robotics/snapshots`, with the existing upstream
revision/digest sidecars. `benchmark.py` reads those resources without importing
preparation or simulator code. The two files in this directory remain generated,
byte-identical compatibility views for existing resource readers; they are not
independently editable task definitions. Historical source links:

- [LIBERO-Pro catalog](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/data_preprocess/robotics/snapshots/liberopro_task_catalog.jsonl)
- [RoboCasa365 target50 catalog](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/data_preprocess/robotics/snapshots/robocasa365_target50.jsonl)
- [LIBERO suite horizons](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/common/execution/robotics/backends/libero/runtime.py)
- [AlphaApollo upstream provenance](https://github.com/tmlr-group/AlphaApollo/blob/main/alphaapollo/data_preprocess/robotics/UPSTREAM.md)

Task identities, order, and RoboCasa horizons are unchanged. LIBERO-Pro has 10
tasks per cell; the unpublished `*_env` perturbations are excluded. RoboCasa has
18 atomic seen, 16 composite seen, and 16 composite unseen tasks.

After regenerating canonical snapshots through their existing pinned-source
producers, refresh or check the compatibility views explicitly from the source
checkout:

```python
from pathlib import Path
from alphadiana.benchmarks.robotics._catalogs import sync_legacy_views

views = Path("alphadiana/benchmarks/robotics")
sync_legacy_views(views)  # Writes only the two named compatibility catalogs.
sync_legacy_views(views, check=True)
```

Tests compare both packaged paths and freeze complete benchmark/public task
projections. No symlinks or new build hooks are required. `liberopro_assets.jsonl`,
the standard LIBERO catalog and the issue-613 RoboCasa snapshot have different
roles or identities and remain separate.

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
