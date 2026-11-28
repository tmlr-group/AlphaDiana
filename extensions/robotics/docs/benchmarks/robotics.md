# LIBERO-PRO and RoboCasa Direct VLA

The `liberopro` and `robocasa` benchmarks run a VLA policy directly in the
simulator through the `direct_vla` harness: no LLM planner, conversation, tool
calls or token usage. Results go through Diana's existing Runner,
`native_episode` scorer, ResultStore and `Artifacts` reader.

- Task catalogs load on CPU; episodes run in a separate simulator interpreter.
- Each benchmark task expands into `episodes` consecutive episodes (default 1),
  and every episode is its own Diana task and record.
- As in the official evaluator, one worker runs a task's episodes in order as a
  *task stream*: one environment, seeded once and reset between episodes, and
  one policy connection.

**Scope.** Resume, parallel streams and other VLA profiles are not implemented
here. Planner execution uses the separate Apollo adapters
([LIBERO-Pro](../../../../alphadiana/integrations/apollo/README.md#libero-pro-robot-episodes),
[RoboCasa](../../../../alphadiana/integrations/apollo/README.md#robocasa-robot-episodes)).
A catalog entry is not a claim that a task has been validated on a real runtime.

## Run

Set `LIBEROPRO_PYTHON` or `ROBOCASA_PYTHON` to the simulator interpreter and
`*_POLICY_VERSION` to the deployed model runtime, start the policy server (see
[Environments](#environments)), then:

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/robotics/liberopro_direct.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/robotics/liberopro_direct.yaml
```

The RoboCasa example (`configs/experiments/robotics/robocasa_direct.yaml`) works
the same way. The LIBERO-PRO example through the Python API:

```python
import os
import alphadiana as ad

artifacts = ad.runner(
    run_id="liberopro_direct", output_dir="results",
    num_samples=1, max_concurrent=1, task_retries=0, redo_all=True,
).compute(
    agent=ad.agent(
        "direct_vla", version="0.1",
        python_executable=os.environ["LIBEROPRO_PYTHON"],
        timeout=1800, environment={"MUJOCO_GL": "egl"},
        policy={"host": "127.0.0.1", "port": 8000,
                "checkpoint": "pi05_libero",
                "runtime_version": os.environ["LIBEROPRO_POLICY_VERSION"]},
    ),
    data=ad.dataset("liberopro", suites=["libero_10_task"], task_indices=[0]),
    scorer=ad.scorer.create("native_episode"),
)

for record in artifacts.records():
    print(record["score_status"], record["score"])
```

Checks, all of which fail before any episode runs:

| Stage | Checks |
| --- | --- |
| `validate` | Runner options, agent configuration, interpreter path |
| `run` (task loading) | Task selection |
| Worker startup | Simulator imports, assets, policy connection |

## Components

| | LIBERO-PRO | RoboCasa365 |
| --- | --- | --- |
| Catalog | 160 tasks in 16 published cells | target50: 18 atomic, 16 seen composite, 16 unseen composite |
| Simulator | LIBERO-PRO source with its published BDDL and initial-state files | RoboCasa365 with matching robosuite and kitchen assets |
| Benchmark API | `vla_eval.benchmarks.libero.benchmark.LIBEROBenchmark` | `vla_eval.benchmarks.robocasa365.benchmark.RoboCasa365Benchmark` |
| Reference policy | OpenPI `pi05_libero` | RoboCasa OpenPI fork, `pi05_pretrain_human300` |
| Action chunk | 10 × 7 | 50 × 12 |

Both execute at most 5 actions from each chunk before observing again.

## Environments

**Simulator interpreter.** Each needs `vla_eval`, NumPy and `openpi_client`,
plus its own simulator stack; the two benchmarks need different stacks. Diana
itself is not installed there: the worker runs as a plain script. The supported
stacks are pinned; see [Runtime provenance](#runtime-provenance).

**Policy server.** An external OpenPI server, started and stopped by the
operator.

- The worker opens one connection per task stream and closes it at the end.
- A server that accepts no connection within 60 seconds fails the stream.
- `policy.checkpoint` and `policy.runtime_version` are recorded as
  declarations; they do not prove which weights were loaded.
- The optional `policy.expected_server_metadata` mapping must match the server
  handshake, or the stream stops before any action.

**LIBERO config.** LIBERO reads its asset paths from
`$LIBERO_CONFIG_PATH/config.yaml` (default `~/.libero`). When the machine has
another LIBERO install, point `LIBERO_CONFIG_PATH` at the LIBERO-PRO checkout's
config through `agent.config.environment`.

## Runtime provenance

Before it connects to the policy server, the worker checks the simulator
runtime against
[`runtime_reference.json`](../../src/alphadiana_robotics/_diana/harness/direct_vla/runtime_reference.json)
(installed as `alphadiana/harness/direct_vla/runtime_reference.json`):

- **Source installs** (`vla_eval`, LIBERO-PRO's `libero`, `robocasa`, and
  RoboCasa's `robosuite`) must be imported from a Git checkout at the pinned
  revision with no modified tracked files.
- **Wheel installs** (LIBERO's `robosuite`, and `mujoco` and `openpi_client` in
  both stacks) must have the pinned distribution version, non-editable wheel
  metadata, and an import origin listed in that distribution's `RECORD`.
  - Editable/source installs and same-name packages shadowing the installed
    wheel are rejected, even when their distribution version matches.
  - Install these dependencies without `pip install -e`; source installs need a
    revision pin instead.
  - This verifies installation identity, not every wheel file's contents.
- **LIBERO-PRO task assets**: each task's BDDL and initial-state files must have
  the SHA-256 digests listed for it in
  [`liberopro_assets.jsonl`](../../src/alphadiana_robotics/_diana/benchmarks/robotics/liberopro_assets.jsonl).
  RoboCasa's separately downloaded kitchen assets are not digested.

Any difference fails the stream, so all of its episodes stay unscored. The
measured runtime, including where each package was imported from, is kept as
the stream's `runtime.json`. Supporting another runtime means changing these
files.

## Configuration

### Task selection

| Option | LIBERO-PRO | RoboCasa |
| --- | --- | --- |
| Tasks | `suites`, `task_indices` (0–9) | `task_names` or `task_groups` (`target50`, `atomic_seen`, `composite_seen`, `composite_unseen`) |
| Scene split | — | `split` (`pretrain` or `target`) |
| `seed` | default 7 | default 7 |
| `episodes` | default 1; at most 50 (its number of initial states) | default 1 |

- Tasks keep catalog order, each followed by its episodes; unknown or duplicate
  selections are rejected.
- The live runtime must agree with the catalog's task identity and horizon.
- LIBERO instructions come from the task's BDDL file; RoboCasa instructions come
  from the reset observation.

### Runner and agent options

- Every run needs `num_samples: 1`, `max_concurrent: 1`, `task_retries: 0` and
  `redo_all: true`.
- Direct runs use the `direct_vla` agent with the `native_episode` scorer. Both
  benchmarks also support the explicit `apollo_robotics` /
  `apollo_robotics_episode` pair (see the Apollo adapters linked above). The
  text adapter is unsupported for robot tasks. Other combinations are rejected
  before any worker starts.
- The call for a task's first episode runs the whole stream; the calls for its
  later episodes read the recorded outcomes.
- Rerunning a task starts a new stream from episode 0 and keeps earlier attempts
  in the attempt archive.

### Timeouts

| Setting | Behaviour |
| --- | --- |
| `agent.config.timeout` | Seconds per episode, so a stream may run for `timeout × episodes`. An explicit `null` removes the wall-clock deadline but keeps native step limits; omitting it keeps the default. |
| `agent.config.policy.infer_timeout_s` | Optional bound on each policy request (e.g. `300` reproduces a five-minute inference limit independently of the episode deadline). Core closes a timed-out connection and rejects further use without retrying the uncertain request. Omit it to keep inference unbounded. |
| `apollo_robotics` `agent_config.timeout: null` | Also accepted; the owned worker still records lifecycle and cleans up native resources. For a Pi episode without a wall cap, the Apollo recipe must also set `session.timeout_s: null`: removing Diana's deadline does not override a finite deadline declared by the agent session. |

Direct policy sockets use Core's bounded startup and public close, with
heartbeat disabled so a synchronous cold JIT call is not cut off by an unrelated
ping deadline.

### LIBERO-Pro subset protocols

- `initial_state_start` selects the first initial-state index of a contiguous
  stream (default 0). The selected range must fit the 50 published states.
- `extra_episode_steps` adds a nonnegative number of policy steps to the catalog
  horizon (default 0); the ten settling actions remain separate.
- For a paired seed/state case in the extended-budget subset, use `seed: s`,
  `episodes: 1`, `initial_state_start: s` and `extra_episode_steps: 1000`.
  Configure each family separately to avoid selecting a Cartesian product of the
  families' different task indices.

### RoboCasa subset protocols

- `source_revision` selects either the current prepared catalog or the
  supported legacy revision `921c9a5736a8d0ea5589657898aadcfa55a6a195`.
  Omitting it keeps the current catalog and task IDs. With an explicit
  revision, the Direct worker requires that exact clean source checkout, plus
  the other pinned runtime requirements.
- `extra_episode_steps` adds a nonnegative number of steps to each task's native
  registry horizon, without a multiplier (default 0).
- For the legacy extended-budget subset, explicitly pair the source revision,
  `split="target"`, seed 0/1/2, `episodes=1` and `extra_episode_steps=1000`
  with the reference records. The resulting per-task budgets (not suite
  ceilings) are:

  | Task | Budget |
  | --- | --- |
  | OpenCabinet | 2050 |
  | PickPlaceDrawerToCounter | 1750 |
  | SetUpCuttingStation | 3400 |
  | WashLettuce | 2650 |
  | ArrangeTea | 3250 |
  | CuttingToolSelection | 2200 |

- In the paired Apollo RoboCasa adapter, each task starts a fresh seeded
  environment at rollout 0, and multiple episodes per Apollo task are rejected.
  Compaction and planner settings remain the Apollo recipe's responsibility.

### Rules for both subset protocols

- Any explicit `source_revision` (even one equal to the current revision) and
  nonzero `initial_state_start` / `extra_episode_steps` enter the task identity
  and native result validation, so they cannot silently reuse a
  default-protocol result. Default IDs, initial states and horizons are unchanged.
- These options do not by themselves qualify a runtime (GPU or otherwise) or
  authorize an experiment.

## Results

| Outcome | Score |
| --- | --- |
| Native success | 1 |
| Policy horizon reached | 0 |
| Invalid episode (see below) | unscored; the stream continues |
| Runtime error | stream stops; all its episodes unscored |

- **Settling.** LIBERO's ten settling actions do not count toward the horizon.
  An initial state that is already successful, or a settling action that
  terminates or succeeds, makes that episode invalid, as AlphaApollo does after
  settling. The official OpenPI evaluator instead ignores success during
  settling and counts it at the first policy action.
- **Runtime errors.** Initialization, inference, simulator, timeout and cleanup
  failures stop the stream and keep their partial evidence. A stream cannot
  resume from the middle, so an episode is scored only if its whole stream
  completed. A stream that stops early, times out or fails cleanup leaves all
  its episodes unscored with their evidence kept, and must be rerun from
  episode 0. Rescoring a run keeps these episodes unscored.
- **Evidence.** An episode's `artifact_manifest.files` lists the stream's
  request, result, server metadata, measured runtime and worker log, plus the
  episode's own action trace, per-inference policy inputs and predicted chunks.
  `Artifacts.file()` reopens them offline; nothing is deleted after the run.

## Comparing with Apollo

- Use identical episodes, checkpoint and runtime, assets, instructions,
  observation/action conversion, seeding, settling and horizon.
- Start a fresh policy server for every task stream on both sides and run the
  streams in the same order. OpenPI's sampling state advances with each
  inference and is not reset between connections, so streams that share a
  server depend on the inferences before them.
- Compare per-step inputs and actions as well as outcomes, and record invalid
  or missing cases.
- Historical benchmark totals are context, not acceptance targets.

See the [upstream evaluation harness](https://github.com/allenai/vla-evaluation-harness).
