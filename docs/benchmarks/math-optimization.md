# Math optimization: raw feedback for self-evolution

Two standalone task packs adapt AlphaApollo's non-obtuse mesh repair and
warehouse MAPF examples and report raw per-case metrics for self-evolution. No
Apollo package, workflow, MCP bridge, or tool is required.

- Each task has ONE fixed largest-scale configuration: 1000 points or 1000
  robots, one public example and three evaluation cases. There are no difficulty
  switches.
- The task contract is a general `solver.py`, not a cached solution for one
  instance.

## Export and run

```bash
python -m pip install -e '.[math-optimization]'
python -m alphacore_cli.evaluation.math_pack --output /absolute/path/math-tasks
```

### Exported pack

The output contains `non_obtuse_mesh/` and `robot_routing/`, each with:

| Entry | Content |
| --- | --- |
| `instruction.md`, `task.toml` | Task statement and metadata |
| `environment/` | Dockerfile, public input, empty solver, instructions |
| `tests/` | Standalone Python verifier and evaluation inputs |

- `sha256.json` records every exported file. Export refuses overwrites.
- Task inputs are identical across exports with the pinned numerical
  dependencies. Evaluation inputs contain no generation seeds.
- Mesh export checks an internal completion certificate but never writes it to
  the task pack.

### Running

1. Set `AD_MATH_TASKS_DIR`, `AD_MATH_LOGS_DIR`, `AD_MATH_RESULTS_DIR`,
   `AD_OPENCODE_IMAGE`, and the usual `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`,
   `OPENAI_API_KEY`.
2. Run `alphadiana run configs/experiments/macro_runs/math_optimization_opencode.yaml`.

- The loader returns task IDs `math_non_obtuse_mesh` and `math_robot_routing`.
  Use them in `benchmark.config.task_ids` to select individual tasks; raw
  directory names and the inherited `tb2_` aliases are also accepted. Omitting
  `task_ids` or passing an empty list loads both tasks.
- The existing OpenCode/OpenClaw/ZeroClaw TB2 container agents own image
  building, agent execution, verifier invocation, and snapshots.
- The local task images install Python 3.12, NumPy 2.2.6 and SciPy 1.14.1.
  Tool/model access is a harness choice; the problem does not mandate a solver
  library.
- Score with the **math_optimization** scorer. The exported `tests/test.sh`
  writes `/logs/verifier/metrics.json` and transports the same JSON via
  `reward.txt`. Do not use the binary `terminal_bench2` scorer, which cannot
  interpret this report.

### Solver contract

Inside the disposable task container the agent edits `/workspace/solver.py`.

- Each evaluation starts a new Python process with ONE input case on stdin and
  expects ONE JSON object on stdout.
- Every case gets 240 seconds, a Linux 4 GiB address-space cap and a 16 MiB
  output cap. Ordinary child process groups are killed on completion or failure.
  These limits are not performance metrics.
- All cases use the same source snapshot; no per-case bests are combined.

## Metrics (no overall optimization score)

Each case reports `valid`, `completed`, `metrics` and `error`. Invalid outputs,
crashes and timeouts have `metrics: null`, never invented zero measurements.
A missing or malformed verifier report is an infrastructure error.

| Task | Raw metrics | Completion |
| --- | --- | --- |
| Mesh | `obtuse_triangles`, `total_angle_excess_degrees`, `max_angle_degrees`, `added_points` | Zero obtuse triangles |
| MAPF | `vertex_conflicts`, `edge_swaps`, `conflicting_robots`, `makespan`, `total_arrival_time` | All robots reach goals legally, with zero conflicts |

**Mesh rules**

- Angles use the maximum angle of each Delaunay triangle. Total excess sums
  `max_angle - 90` only for triangles above `90 + 1e-8` degrees.
- Added points must remain in the original convex hull. Exact/near duplicates
  (distance <= 1e-10), omitted triangulation vertices and outputs above 3000
  added points are rejected.
- Canonical coordinate ordering makes evaluation invariant to submission order.
- Maximum angle is diagnostic; after completion a smaller angle is not a
  separate requirement.
- Input points are shuffled and axes exchanged to remove row-order and
  orientation assumptions without adding arbitrary rotation roundoff.

**MAPF rules**

- 89x89 warehouses, 1000 robots and a 400-step horizon.
- Collision events do not block movement: a k-robot vertex occupancy contributes
  k*(k-1)/2 per step; an opposite-direction pair contributes one edge swap.
  Distinct involved robots are counted once across the entire episode.
- Short paths wait through step 400, and goal robots remain obstacles to other
  robots. Arrival means the time after which a robot stays at its goal.
- Costs are reported even for colliding paths; that does not imply feasibility.
- Illegal moves or unfinished robots invalidate the submission. There is no
  partial arrival reward.

**Consuming the metrics**

- For self-evolution, consume `ScoreResult.metadata.math_optimization.cases` (or
  `metrics.json`) directly. There are no weights, normalization or ranking
  policy, and `metadata.optimization_score` is null.
- Diana's required numeric `score` is ONLY 0/1 for all-case completion, with
  `score_semantics: completion_only`; it is not an optimization reward.
- Diana does not implement an evolution loop.

## Container regression smoke

After installing the math extra and pytest, run the opt-in Linux container test:

```bash
ALPHADIANA_TEST_MATH_CONTAINER=1 ALPHADIANA_TEST_MATH_ENGINE=podman \
  python -m pytest tests/integration/test_math_optimization_container.py -q
```

Use `ALPHADIANA_TEST_MATH_ENGINE=docker` for Docker; the selected engine must be
on `PATH`. The test:

1. builds the exported Dockerfiles;
2. verifies all three full-size cases per task and scores the raw reports;
3. destroys the original containers and replays their retained snapshots;
4. checks that candidate crashes keep absent metrics;
5. removes test-owned containers and images.

The solvers are constructed software fixtures: no mesh repairs and independent
shortest paths for the robots. Both are valid but incomplete. This is an execution
and scoring regression, not an OpenCode/model quality or optimization benchmark.

## Evaluation boundaries and current validation limits

**Scale and feasibility**

- These are the largest existing Apollo scales, not empirically proven
  "hardest" settings.
- Mesh certificates are checked at export. MAPF generation checks map
  connectivity and endpoint uniqueness; it does NOT claim a certified
  collision-free solution within 400 steps for every warehouse. Do not tighten
  the horizon based only on connectivity.
- Warehouse endpoints have an explicitly sorted sampling order, so scores are not
  comparable with Apollo's version of the task.

**Held-out data**

- The three evaluation cases are distinct from the public example, but their
  source seeds are shipped. Repeated feedback on them makes them a development
  set, not an untouched final test. No separate private final suite is included.

**Isolation**

- The inherited TB2 runtime mounts `/tests` read-only at container startup and
  runs the agent in the task environment. Read-only is NOT secrecy or
  tamper-proof isolation from a privileged agent.
- Use these packs for trusted research runs in disposable containers; never
  execute arbitrary submissions directly on a host with credentials.
- A hardened adversarial evaluator (protected test inputs, separate verifier
  container, authenticated result transport) is out of scope. The subprocess
  limits and environment filtering do not create such a boundary.

Source provenance and modifications are in the packaged `NOTICE.md`.
