# Apollo compatibility and robotics entry points

[The Apollo harness](../../harness/apollo/README.md) owns Diana's Apollo
execution. This package keeps the import surface and documents the robotics
entry points that the [robotics extension](../../../extensions/robotics/README.md)
supplies.

## Imports and dependencies

- `from alphadiana.integrations.apollo import ApolloAgent` is the canonical
  import; `alphadiana.integrations.apollo.adapter` is an exact module alias for
  existing clients. [`adapter.py`](adapter.py) forwards old imports.
- The adapter uses Apollo's installed public execution API and imports the
  optional provider only during setup/validation.
- Diana's base installation, other agents, data/scoring and capture readers do
  not require Apollo. No sibling checkout, editable provider, submodule or
  private Apollo implementation is used.
- Missing or incompatible providers raise explicit errors. Provider artifacts
  must belong to the approved offline combination.
- Install the robotics extension with matching Diana and Apollo wheels.

## Robotics agents and scorers

| Agent | Scorer | Use |
| --- | --- | --- |
| `apollo_robotics` (version `robotics-api.v1`) | `apollo_robotics_episode` | Apollo agent recipes (including Pi-backed recipes) on LIBERO-Pro, RoboCasa and RoboDojo |
| `apollo_direct_vla` | `apollo_direct_vla_episode` | Planner-free Direct RoboDojo recipes; Direct never invokes a planner |
| `apollo_robotics_replay` | `apollo_robotics_replay_episode` | Model-free `replay` driver; a diagnostic, not a method result |

- Do not pair `apollo_robotics` with the Direct VLA `native_episode` scorer or the
  text-only `apollo` adapter; the text adapter cannot substitute for these paths.
- The base Diana import does not import Apollo or start a simulator.

### Common adapter contract

- **Required options:** `python_executable` and `config_paths`, a mapping from
  Diana task IDs to absolute Apollo recipe paths. Supply one frozen recipe per
  selected task UID.
- **Deadline:** `timeout` is Diana's per-episode process deadline in seconds:
  7800 by default for agent recipes and 3600 for planner-free (Direct, replay)
  recipes. Direct accepts `timeout=None` for a protocol with no episode
  wall-clock cap (its inference/startup budgets stay in the Apollo recipe); agent
  recipes keep the finite deadline.
- **Runner settings:** one sample, zero task retries and `redo_all=true`. Run
  serially unless RoboDojo [`gpu_slots`](#concurrent-episodes) are configured.
- **Provider:** the child interpreter must contain the installed compatible
  Apollo provider. Its public robotics API must expose
  `read_robotics_episode_plan` and `read_episode`; incompatible providers fail
  before live execution.
- **Recipe:** each frozen recipe describes exactly one fresh episode with no
  ensemble and no memory, over Diana-prepared, integrity-checked dataset inputs.
  Before starting resources, the child checks the planned case against Diana's
  scheduled task (the checked fields per benchmark are listed below). Planner
  identity, tools, compaction and model-serving settings remain explicit
  recipe/runtime inputs.

### Process lifecycle and scoring

- Diana launches an owned subprocess with its native-process lifecycle. The
  explicit deadline covers configuration and execution, followed by bounded
  process-group cleanup. An invocation marker also reclaims same-user detached
  descendants on supported hosts; install `alphadiana[native-process]`. This is
  process ownership, not a filesystem sandbox.
- Worker errors and timeouts keep partial artifacts and cannot become native
  scored zeros.
- Scoring and offline rescoring reopen Apollo's validated plan and episode
  evidence with their identity/digest checks. They do not trust the planner's
  answer, regenerate a trajectory, accept fake-backend evidence, or change native
  success predicates.
- Valid native failures keep score zero; system-invalid executions stay unscored.
  The caller may also report scheduled-case aggregates, with invalid cases kept
  identifiable in that separate accounting layer.

## LIBERO-Pro robot episodes

Each LIBERO-Pro recipe uses an agent driver and no resume. The port uses ten
settling steps, ten predicted actions and five replan steps. The child checks the
planned suite, task, simulator seed, rollout, initial state, horizon and
BDDL/initial-state hashes.

For an independently seeded episode at state `s`:

| Side | Setting |
| --- | --- |
| Apollo recipe | `profile.simulator_seed: s`, `profile.numpy_seed: s`, `profile.rollouts_per_task: 3`, `profile.task_stream_start: s`, `coverage.rollouts: [s]` |
| Diana dataset | `initial_state_start: s` with `episodes_per_task: 1` |

The two must agree on the resulting native plan; a seed alone does not select a
native initial state. The adapter checks the plan before execution and again
during scoring. It does not replay a discarded prefix or weaken the default
contiguous stream contract.

## RoboCasa robot episodes

`apollo_robotics` / `apollo_robotics_episode` accept one fresh RoboCasa episode
per task.

- Diana binds the prepared task name/index, scene split, simulator seed, exact
  RoboCasa/robosuite revisions and per-task step budget to Apollo's plan before
  execution.
- RoboCasa uses rollout 0, no settling actions, 50×12 policy predictions and at
  most five actions before replanning.
- It reads the instruction sampled by the environment; a catalog name does not
  replace that instruction.

For the extended-budget subset, select the catalog explicitly:

```python
data = ad.dataset(
    "robocasa", task_names=["OpenCabinet"], seed=s, episodes=1,
    source_revision="921c9a5736a8d0ea5589657898aadcfa55a6a195",
    split="target", extra_episode_steps=1000,
)
```

Prepare the matching Apollo dataset with the same source revision, scene split
and extra steps. The Apollo recipe must select exactly that task and rollout 0,
use an agent driver and a real RoboCasa backend, and keep cross-episode memory
disabled. The adapter rejects mismatched scenes, versions, horizons and action
protocols. Contract validation and simulator/model qualification remain separate
evidence.

## RoboDojo native cases

### Dataset

`robodojo` reads the integrity-checked `prepare_robodojo` output and the frozen
`private/robodojo_panel.json`.

| Option | Default | Meaning |
| --- | --- | --- |
| `root` | — | Preparation root. |
| `dataset_name` | `robodojo_panel60` | Prepared dataset. |
| `dataset_version` | `v1` | Prepared version. |
| `task_indices` | all | Optional task selection. |

- Each task is one fresh layout-zero case in that dataset's evaluation group.
  The full 60-row prepared panel is checked before selecting tasks.
- Prepare groups 0/1/2 separately; group, simulator initialization seed, policy
  seed and selected layout are distinct identities.

### Recipes

- Use `apollo_robotics` for an Apollo agent recipe or `apollo_direct_vla` for a
  planner-free Direct recipe. Both call Apollo's public
  planning/execution/readback API.
- Each recipe must select the same prepared task and rollout zero, a real
  RoboDojo backend, no memory, no ensemble and fresh serial execution.
- The child checks the exact panel/case/source, evaluation group, native horizon
  plus any explicit step extension, prediction horizon 50 and replan interval 10
  before resources start. Native layout skips and their evidence stay owned by
  Apollo's worker.
- RoboDojo's native cameras/state, server-owned transforms, model warmup and
  continuous grippers are unchanged.

```python
result = ad.runner(redo_all=True, task_retries=0, max_concurrent=1).compute(
    data=ad.dataset("robodojo", root="/path/to/prepared", task_indices=[5, 6, 8, 9]),
    agent=ad.agent("apollo_direct_vla", version="robotics-api.v1",
        python_executable="/path/to/installed/provider/bin/python", timeout=None,
        config_paths={"PREPARED_TASK_UID": "/path/to/that-case.yaml"}),
    scorer=ad.scorer.create("apollo_direct_vla_episode"),
)
```

`apollo_robotics_replay` runs Apollo's model-free `replay` driver (recipe
`examples/robotics/configs/runs/robodojo_replay.yaml`) to check that this entry
leaves a recorded trace's scene, steps and native verdict unchanged. Compare its
worker records with Apollo's `replay_compare` tool.

A selected-case diagnostic regression does not establish a full official
benchmark score or promote incomplete model provenance. Native/model
installation and GPU acceptance must run separately.

### RoboDojo Fast subset

`robodojo_fast10_v1` freezes the ten Fast cases: layout group 1, tasks
`arrange_largest_number`, `classify_objects`, `build_tower`, `fold_clothes` and
`cover_blocks`, layouts 0 and 1, each the verbatim official case. Prepare it
with:

```python
prepare_robodojo.prepare(native_checkout=..., eval_seed=1, fast=True,
                         dataset_name="robodojo_fast10")
```

Every case is one fresh episode at its exact layout; a native replacement layout
is an error. An agent episode runs under Apollo's 6000 s episode clock.

| Run | How |
| --- | --- |
| Direct VLA | `configs/experiments/robotics/robodojo_fast10_direct.yaml` (`panel: fast10`) with Apollo's `robodojo_fast10_direct.yaml` recipe. Fast decoding is pre-registered as predict 50, execute 10. |
| Apollo agent | Write the ten per-case recipes and the experiment from one method recipe, then run it (see below). |
| Official-loop diagnostic | `robodojo_fast5x50_officialloop_v1` (see below); never the Fast control. |

Apollo agent run (`case_ids` selects a subset):

```bash
python -m alphadiana.integrations.apollo.robodojo_fast10 \
  --method /path/to/apollo/robodojo_fast10_agentic.yaml \
  --root /path/to/prepared --python /path/to/provider/bin/python --output fast10-agent
alphadiana run fast10-agent/experiment.yaml
```

#### Method recipes

- The method may be any Apollo agent recipe on the RoboDojo backend, for example
  Apollo's GPT default `robodojo_default_toolset_gpt.yaml` (Pi with an external
  provider) under a host overlay that sets the rd-sim `worker_command`.
- A method recipe may live outside AlphaApollo and inherit its run recipes. The
  writer adds the installed checkout's `examples/robotics/configs/runs` to each
  case recipe's search path, so the method sets no `hydra.searchpath` of its own
  (Hydra accepts one only in the primary config, and the writer composes the
  method through a generated head). Diana's general baselines (Vanilla model, Pi
  coding agent) are such recipes; see
  [General RoboDojo baselines](../../../extensions/robotics/docs/benchmarks/robotics-general-baselines.md).
- The writer composes the method once and resolves the `worker_command` once,
  freezing it into every case recipe. Run it in the run's environment: every
  `${oc.env:...}` the recipe needs without a default (for example
  `ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT`) must already be set.
- A case recipe adds only its search path, the layout cursor, coverage and the
  6000 s clock; a GPU slot adds only the worker port.

#### Runtime requirements

- **Episode interpreter.** Diana starts the worker as
  `<python_executable> -I robotics_worker.py`, and `-I` ignores `PYTHONPATH`.
  Install `alphadiana` and `alphadiana-robotics` in that interpreter (a wheel or
  a `.pth` file) beside the Apollo provider.
- **rd-sim site pin.** An rd-sim worker also needs Apollo's `rdsim_site` pin in
  that interpreter. Add a `.pth` file whose single line puts it first:
  `import sys; sys.path.insert(0, '<rdsim_site dir>')`. A plain path line is
  appended after the standard library, so a distribution `sitecustomize`
  (Debian/Ubuntu system Python) would load instead. Keep `RDSIM_HOST_ROBODOJO` in
  the runner's environment (Apollo's `components/rdsim-worker.md` documents that
  pin); otherwise every case fails with
  `Fast RoboDojo case differs from its frozen catalog`.
- **One environment per run.** Every episode inherits the runner's environment,
  so the recipe's `${oc.env:...}` values (`ALPHAAPOLLO_ROBODOJO_DATASET`,
  `APOLLO_ROBODOJO_CHECKOUT`, `ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT`,
  `ALPHAAPOLLO_ROBOTICS_RUN_DIR`, the Pi CLI and agent directory) hold for the
  whole run.
- **Run directory.** Use a new `ALPHAAPOLLO_ROBOTICS_RUN_DIR` for each run.
  Concurrent episodes share it: the agent workspaces and the workspace archive
  (tool receipts, `workspace-archive/<environment_execution_id>`) are written
  there, outside the Diana record. The record's `episode.json` names the id under
  `driver_attempts[].decision.evidence.agent.robotics_execution.environment_execution_id`.
  The artifact root is content-addressed and may be shared.
- **rd-sim bind root.** The rd-sim launcher mounts only the `root` of
  `RDSIM_LAUNCH_CONFIG`; keep Diana's `output_dir` and the run directory below it.
- **GPU memory.** `gpu_slots` does not see GPU memory held by other processes.
  Size `per_gpu` to what they leave free (one RoboDojo simulator holds about
  6.5 GB).

#### Official-loop diagnostic

`robodojo_fast5x50_officialloop_v1` is the five Fast tasks' complete official
group-1 streams (rollouts 0..49 with random variants, 250 cases), decoded by the
official Pi0.5 client loop (execute all 50). It is the Direct VLA gate's per-task
check against `rd-sim eval <task> native 1` and runs only through
`apollo_direct_vla`.

1. Prepare it with `official_loop=True`.
2. Write its experiment with `--agent apollo_direct_vla` and Apollo's
   `robodojo_fast5x50_direct_officialloop.yaml` method recipe.
3. Each variant runs in catalog order from layout zero. Diana records the
   admitted cursor and selected native layout, then starts the next rollout at
   the selected layout plus one. A missing predecessor or unverified reset stops
   that stream.

### Concurrent episodes

`gpu_slots` lets `apollo_robotics` and `apollo_direct_vla` run RoboDojo episodes
concurrently. `direct_vla` with `apollo_config` runs Apollo's own batch, which
assigns no GPU per episode and no start stagger; use `apollo_direct_vla` with
`gpu_slots` for concurrent RoboDojo Direct VLA runs.

```yaml
agent:
  name: apollo_robotics
  config:
    python_executable: /path/to/provider/bin/python
    config_paths: {TASK_UID: /path/to/case.yaml}
    timeout: 7800            # backstop above Apollo's 6000 s episode clock
    gpu_slots:
      gpus: [0, 1]           # host GPU indices
      per_gpu: 3             # ~6.5 GB per sim: 3 on 24 GB, 5 on 40 GB, ~10 on 80 GB
      worker_port_base: 19200
      stagger_s: 180
    reportable: true
    rd_setup_result: /home/USER/.local/share/rd-sim/user/verify/setup-result.json
max_concurrent: 6
```

#### Slots

- Each running episode owns one slot: a host GPU index, exported to Apollo's
  rd-sim launcher as `ROBODOJO_GPU`, and its own worker port, passed to Apollo as
  the only recipe override. Seeds, case, horizon and budgets are unchanged.
- Slots fill one GPU before the next. Starts on the same GPU wait `stagger_s`
  (default 180 s); waiting happens before the episode deadline.
- Set Runner `max_concurrent` between 1 and the number of slots.
- Slots require a `worker_command` that starts `rdsim_launch.py` (only it reads
  `ROBODOJO_GPU`).
- More than one slot requires either the shared external VLA service
  (`deployment.options.lifecycle: external`) or an agent with no VLA at all
  (`driver.type: agent` with neither `deployment` nor `policy`), which starts no
  policy service. Every other recipe is refused for concurrent episodes, by the
  worker's slot check and by the reportable gate alike: a managed VLA would start
  one policy server per episode.

#### Host-wide ownership

- Every run of one user on the host takes flock files under
  `gpu_slots.ledger_dir` (default `$TMPDIR/alphadiana-robodojo-slots-<uid>`), one
  per GPU seat and one per port, so a method run and its VLA-only control never
  double-book.
- Start times share one ledger: `stagger_s` per GPU and at most
  `host_max_starting` simulator starts (default 2) within `host_starting_s`
  (default 240 s) per host, as `rd-slots` advises. Raise them only on a lightly
  loaded host. Both are recorded on every record.
- Each reservation names its owner process. A future reservation whose owner is
  gone is dropped on the next acquire, so a killed run never delays later runs.
  Other users' simulators remain `rd-slots`' concern.

#### Interrupting a run

On SIGTERM or SIGINT:

1. The Runner stops dispatching. The agent sends SIGTERM, without blocking, to
   every in-flight worker and its `rdsim_launch` processes (they run in their own
   session).
2. Each in-flight task takes its normal path: the 30 s grace, a kill of what
   remains, an infrastructure-invalid `runner_terminated` record written to the
   results JSONL, and its slot released (reclaimed at once, or retired instead of
   waiting out a quarantine).
3. The signal is delivered again (exit status 143 for SIGTERM,
   `KeyboardInterrupt` for SIGINT).

A watchdog ends the process 60 s after the signal regardless, and a second
signal ends it at once. A killed worker gets 30 s after SIGTERM to tear rd-sim
down; its slot returns only once the port is free and no process with its
`RD_CACHE` remains, and is retired for the run if it never clears.

### Outcomes and reportable runs

| Outcome (`metadata.robotics_outcome`) | When | Effect |
| --- | --- | --- |
| Valid episode | Verified native evidence | Scored (see below). |
| `infra_invalid` | Worker crash, Diana deadline kill, or evidence that is not VALID; `infra_reason` is `worker_failed`, `diana_timeout` or `evidence_invalid` | Keeps its error; unscored (`correct` and `score` are null) on scoring and rescoring. A killed episode also records `evidence_at_kill` (whether a VALID verdict already existed; audit only). |
| `protocol_error` | A task without a recipe, a recipe edited after the reporting gate, or evidence or a worker bound to another case, driver or backend | Stops the run; every later episode is refused without starting. |
| `official_exclusion` (`finish_reason: native_unstable_excluded`) | A verified official RoboDojo instability exclusion | Unscored and outside the denominator, but neither a failure nor infrastructure-invalid. |

`native_episode` rescoring treats an incomplete Direct VLA episode as
infrastructure-invalid too.

#### Scores

- For a VALID Apollo episode, `correct` is the official 0/1 success and `score`
  is the official RoboDojo graded score (0–1) that Apollo's worker recorded as
  `native_score` after the episode's last action. Without one, `score` falls back
  to `float(correct)`.
- `score_metadata.score_source` says which (`native_graded` or
  `success_fallback`). `score_metadata` also carries `native_score_raw` (0–100),
  `score_tiers_completed`, `score_tiers`, `native_score_error` and Apollo's
  per-episode `process_metrics`.
- Generic exports average the stored `score`, which can mix graded scores and
  success fallbacks.

#### Summaries

`robotics_summary(records)` reports success over valid primary episodes and
counts infra-invalid, protocol-error and excluded episodes apart, with
replacements beside the primary numbers. Use it for robotics reports: Diana's
planned-sample views (`avg@k`, `pass@k`, expected-sample accuracy) count every
unscored episode as a failure.

For `primary`, `replacements` and each native task under `per_task`, it adds:

- `mean_graded_score` over graded valid episodes, with `graded_scored` and
  `graded_missing`;
- `process_metrics`: means of the numeric process metrics and stop-reason counts.
  Each tool count uses episodes that recorded its count map; a tool absent from a
  recorded map contributes zero.

Use `mean_graded_score` for the graded metric and `success_rate` for success.
Field definitions are in Apollo's `docs/domains/robotics/eval_setting.md`
("Reported metrics").

#### Replacement attempts

- A replacement attempt is a new run with a new `run_id` and
  `attempt: {role: replacement, replaces_run_id: ..., reason: ...}`. An in-place
  redo of a tracked run is refused.
- `robotics_attempts(records)` keeps one primary record per task sample and
  matches each replacement to that primary's `run_id`. For older primary rows
  without `run_id`, supply their source run ID when combining result files with
  replacements.

#### The `reportable: true` gate

A reportable run refuses to start unless all of these hold:

- `RDSIM_LAUNCH_CONFIG` names a launch config with `num_envs` 1 and a pinned
  image.
- The host's `rd-setup` verdict (`rd_setup_result`, default under
  `~/.local/share/rd-sim/user`) is `usable` and was recorded on this host
  (rd-setup records no hostname, so its fingerprint's kernel, CPU and memory are
  compared), for this image, and for the model and driver of every GPU the run
  uses.
- Every recipe declares backend `enable_depth` and `enable_calibration` (main
  results: RGB + calibration, no depth).
- Every recipe, resolved by the episode interpreter, is a fresh one-episode
  RoboDojo recipe with the selected driver and, for agent recipes,
  `episode_timeout_s: 6000` and a `worker_command` through `rdsim_launch.py`.
- Diana's agent deadline is at least 7800 s.
- The Apollo, Core and Diana packages, as the episode interpreter imports them,
  and the runner's own Diana have no uncommitted or untracked files (installed
  wheels record their version).

Every record stores the resulting provenance (code commits, recipe digests,
model, endpoint, sampling and thinking settings, observation mode, rd-setup
verdict and host class, launch config digest) and each episode's GPU slot.

## Application integration boundary

- Invoke Apollo through its documented optional public execution APIs. Diana owns benchmark task binding and evidence interpretation.
- Keep reusable runtime mechanisms in Core and application-specific solving policy in Apollo.
- Use the integration guide and the relevant tests before changing public import or retained-result contracts.

## Verification

Use [tests for this capability](../../../tests/unit/integrations/README.md) to select affected tests.

Parent guide: [System compatibility imports](../README.md).
