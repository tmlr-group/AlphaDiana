# Resident Direct VLA evaluations

Use Diana's existing `direct_vla` agent with `apollo_config`. Apollo owns native
harness workers; the externally started OpenPI service owns model lifetime.
Diana must not create an additional model process or episode worker pool.

Start the model using Apollo's `domains.robotics.policy.serving.openpi` entry.
Select `deployment.options.lifecycle: external` in the complete Apollo recipe,
and keep its `execution.harness_endpoint` consistent with the native service URL.
The server's `--max-batch` is configured at startup; the default production path
does not depend on experimental control files or runtime batch mutation.

```python
import sys
from pathlib import Path

import alphaapollo
import alphadiana as ad

# Resolve an existing Apollo recipe from its source checkout. The shipped
# episode-parallel LIBERO example already selects the external OpenPI
# lifecycle (deployment: remote) and the shared harness endpoint.
apollo_recipe = (
    Path(alphaapollo.__file__).resolve().parents[1]
    / "examples/robotics/configs/runs/libero_openpi_pi05_episode_parallel.yaml"
)

results = ad.runner(
    run_id="libero-resident",
    output_dir="runs/libero-resident",
    max_concurrent=16,
    num_samples=1,
    task_retries=0,
    redo_all=True,
).compute(
    agent=ad.agent(
        "direct_vla", version="0.1",
        apollo_config=str(apollo_recipe),
        python_executable=sys.executable,
        timeout=172800,
    ),
    data=ad.dataset("libero", suites=["libero_spatial"], episodes=50, seed=7),
    scorer=ad.scorer.create("native_episode"),
)
```

The supplied Apollo recipe must select these same tasks and initial states.
This example retains 50 rollouts rather than silently substituting a tuning
panel. Use explicit, matching selections for any smaller diagnostic run.
RoboCasa and RoboDojo retain whole-task reset streams; LIBERO/Pro episode shards
retain their required prefix resets. Do not change those policies to fill batches.

Complete-frame evidence belongs to the benchmark's existing recording path.
Core may encode copies in background threads, but every submitted image must be
persisted and all pending work drained before the run is accepted. Retain
per-episode success, invalid/error categories, batch metadata and artifact refs.

Report warm-service online time separately from one-time model load, compilation,
warmup and shutdown. Online time includes environment startup/reset, rollouts,
result writes and owned-worker cleanup. A resident service has cumulative stats;
per-run counts must be selected using the episode records, not the final lifetime
service total. A case's native score is never inferred from batching statistics.

The benchmark registry, scorer and task admission already implement this route.
No additional Diana scheduler, service controller or alternate scoring path is
required for these optimizations.
