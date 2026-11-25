# LIBERO-PRO and RoboCasa Direct VLA

The `liberopro` and `robocasa` benchmarks load task catalogs on CPU. The
`direct_vla` harness runs policy episodes in a separate simulator interpreter,
with no LLM planner, conversation, tool calls, or token usage. Results go
through Diana's existing Runner, `native_episode` scorer, ResultStore, and
`Artifacts` reader.

Each benchmark task expands into `episodes` consecutive episodes (default 1),
and every episode is its own Diana task and record. As in the official
evaluator, one worker runs a task's episodes in order as a *task stream*: one
environment, seeded once and reset between episodes, and one policy connection.

**Direct VLA scope.** Resume, parallel streams and other VLA profiles are not
implemented here. LIBERO-Pro planner execution uses the separate
[Apollo robotics adapter](../../../../alphadiana/integrations/apollo/README.md#libero-pro-robot-episodes).
A catalog entry is not a claim that a task has been validated on a real runtime.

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

Each simulator interpreter needs `vla_eval`, NumPy, and `openpi_client`, plus
its own simulator stack; the two benchmarks need different stacks. Diana itself
is not installed there: the worker runs as a plain script. The supported stacks
are pinned; see [Runtime provenance](#runtime-provenance).

The policy is an external OpenPI server, started and stopped by the operator.
The worker opens one connection per task stream and closes it at the end; a
server that accepts no connection within 60 seconds fails the stream.
`policy.checkpoint` and `policy.runtime_version` are recorded as declarations;
they do not prove which weights were loaded. The optional
`policy.expected_server_metadata` mapping must match the server handshake, or
the stream stops before any action.

LIBERO reads its asset paths from `$LIBERO_CONFIG_PATH/config.yaml` (default
`~/.libero`). Point `LIBERO_CONFIG_PATH` at the LIBERO-PRO checkout's config
through `agent.config.environment` when the machine has another LIBERO install.

## Runtime provenance

Before it connects to the policy server, the worker checks the simulator
runtime against `alphadiana/harness/direct_vla/runtime_reference.json`:

- Packages installed from source (`vla_eval`, LIBERO-PRO's `libero`,
  `robocasa`, and RoboCasa's `robosuite`) must be imported from a Git checkout
  at the pinned revision with no modified tracked files.
- Wheel installs (LIBERO's `robosuite`, and `mujoco` and `openpi_client` in
  both stacks) must have the pinned distribution version, non-editable wheel
  metadata, and an import origin listed in that distribution's `RECORD`.
  Editable/source installs and same-name packages shadowing the installed wheel
  are rejected, even when their distribution version matches. Install these
  dependencies without `pip install -e`; source installs need a revision pin
  instead. This verifies installation identity, not every wheel file's contents.
- A LIBERO-PRO task's BDDL and initial-state files must have the SHA-256
  digests that `alphadiana/benchmarks/robotics/liberopro_assets.jsonl` lists
  for it.

Any difference fails the stream, so all of its episodes stay unscored. The
measured runtime, including where each package was imported from, is kept as
the stream's `runtime.json`. RoboCasa's separately downloaded kitchen assets
are not digested. Supporting another runtime means changing these files.

## Run

Set `LIBEROPRO_PYTHON` or `ROBOCASA_PYTHON` to the simulator interpreter and
`*_POLICY_VERSION` to the deployed model runtime, then:

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/robotics/liberopro_direct.yaml
python -m alphacore_cli.evaluation.commands run configs/experiments/robotics/liberopro_direct.yaml
```

The RoboCasa example (`configs/experiments/robotics/robocasa_direct.yaml`) works the same
way. The LIBERO-PRO example through the Python API:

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

`validate` checks the Runner options, the agent configuration, and the
interpreter path. `run` checks the task selection when it loads the tasks, and
the worker checks simulator imports, assets, and the policy connection when it
starts; all of these fail before any episode runs.

**Task selection.** LIBERO-PRO takes `suites` and `task_indices` (0–9).
RoboCasa takes `task_names` or `task_groups` (`target50`, `atomic_seen`,
`composite_seen`, `composite_unseen`) and `split` (`pretrain` or `target`).
Both take `seed` (default 7) and `episodes` (default 1; at most 50 for
LIBERO-PRO, its number of initial states). Tasks keep catalog order, each
followed by its episodes; unknown or duplicate selections are rejected. The
live runtime must agree with the catalog's task identity and horizon. LIBERO
instructions come from the task's BDDL file and RoboCasa instructions from the
reset observation.

**Explicit LIBERO-Pro subset protocols.** `initial_state_start` selects the first
initial-state index of a contiguous stream (default 0). The selected range must
fit the 50 published states. `extra_episode_steps` adds a nonnegative number of
policy steps to the catalog horizon (default 0); the ten settling actions remain
separate. For a paired seed/state case in the extended-budget #647 subset, use
`seed: s`, `episodes: 1`, `initial_state_start: s`, and
`extra_episode_steps: 1000`. Configure each family separately to avoid selecting
a Cartesian product of the families' different task indices. Nondefault state
and horizon settings enter the task identity and native result validation;
changing them cannot silently reuse a default-protocol result. Default IDs,
initial states and horizons are unchanged. These options do not themselves
qualify a runtime or authorize an experiment.

**Runner options.** Every run needs `num_samples: 1`, `max_concurrent: 1`,
`task_retries: 0`, and `redo_all: true`, and Direct runs use the
`direct_vla` agent with the `native_episode` scorer. Both benchmarks additionally
support the explicit `apollo_robotics` / `apollo_robotics_episode` pair described
in the optional integration above; the text adapter remains unsupported for
robot tasks. Other combinations are rejected before any worker starts. The call for a task's first episode runs the
whole stream; the calls for its later episodes read the recorded outcomes.
`agent.config.timeout` is in seconds per episode, so a stream may run for
`timeout × episodes`. Rerunning a task starts a new stream from episode 0 and
keeps earlier attempts in the attempt archive.

An explicit `timeout: null` omits the wall-clock deadline while retaining native
step limits; an omitted timeout keeps the existing default. This is useful for
reproducing a reference launcher without a wall-clock cap. Direct policy sockets
use Core's bounded startup and public close, with heartbeat disabled so a
synchronous cold JIT call is not cut off by an unrelated ping deadline.

The optional `apollo_robotics` adapter also accepts an explicit
`agent_config.timeout: null`. Its owned worker still records lifecycle and cleans
up native resources. For a Pi episode without a wall cap, the Apollo recipe must
also explicitly set `session.timeout_s: null`; removing Diana's deadline does not
override a finite deadline declared by the agent session.

`agent.config.policy.infer_timeout_s` optionally bounds each policy request.
For example, `infer_timeout_s: 300` preserves a reference's five-minute inference
limit independently of the episode deadline. Core closes a timed-out connection
and rejects further use without retrying the uncertain request. Omit this option
to retain the existing unbounded inference behavior.

## Results

Native success scores 1; reaching the policy horizon scores 0. LIBERO's ten
settling actions do not count toward the horizon. An initial state that is
already successful, or a settling action that terminates or succeeds, makes
that episode invalid: it stays unscored and the stream continues with the next
episode, as AlphaApollo does after settling. The official OpenPI evaluator
instead ignores success during settling and counts it at the first policy
action.

Initialization, inference, simulator, timeout, and cleanup failures are runtime
errors: they stop the stream and keep their partial evidence. A stream cannot
resume from the middle, so an episode is scored only if its whole stream
completed. A stream that stops early, times out, or fails cleanup leaves all of
its episodes unscored, with their evidence kept, and must be rerun from episode
0. Rescoring a run keeps these episodes unscored.

An episode's `artifact_manifest.files` lists the stream's request, result,
server metadata, measured runtime, and worker log, plus the episode's own
action trace, per-inference policy inputs, and predicted chunks.
`Artifacts.file()` reopens them offline; nothing is deleted after the run.

## Comparing with Apollo

Use identical episodes, checkpoint and runtime, assets, instructions,
observation/action conversion, seeding, settling, and horizon. Start a fresh
policy server for every task stream on both sides and run the streams in the
same order: OpenPI's sampling state advances with each inference and is not
reset between connections, so streams that share a server depend on the
inferences before them. Compare per-step inputs and actions as well as
outcomes, and record invalid or missing cases. Historical benchmark totals are
context, not acceptance targets.

References: Diana [#127](https://github.com/tmlr-group/AlphaDiana/issues/127)
and [#82](https://github.com/tmlr-group/AlphaDiana/pull/82), Apollo
[#585](https://github.com/tmlr-group/AlphaApollo/pull/585) and
[#572](https://github.com/tmlr-group/AlphaApollo/pull/572), and the
[upstream evaluation harness](https://github.com/allenai/vla-evaluation-harness).

### Explicit RoboCasa subset protocols

`source_revision` selects either the current prepared catalog or the supported
issue613 revision `921c9a5736a8d0ea5589657898aadcfa55a6a195`. Omitting it keeps the
current catalog and existing task IDs. An explicit revision enters task identity
and native result validation; the Direct worker requires that exact clean source
checkout, retaining the other pinned runtime requirements.

`extra_episode_steps` adds a nonnegative number of steps to each task's native
registry horizon, without an additional multiplier. It defaults to zero and
enters nondefault task IDs and result validation. For the legacy issue647
subset, explicitly pair source revision, `split="target"`, seed 0/1/2,
`episodes=1` and `extra_episode_steps=1000` with the historical records. The six
extended budgets are OpenCabinet 2050, PickPlaceDrawerToCounter 1750,
SetUpCuttingStation 3400, WashLettuce 2650, ArrangeTea 3250 and
CuttingToolSelection 2200. These are per-task budgets, not suite ceilings.

Planner execution also supports the paired
[Apollo RoboCasa adapter](../../../../alphadiana/integrations/apollo/README.md#robocasa-robot-episodes).
Each task starts a fresh seeded environment at rollout 0; multiple episodes per
Apollo task are rejected. Compaction and planner settings remain the Apollo
recipe's responsibility. These options do not qualify a GPU runtime by themselves.
