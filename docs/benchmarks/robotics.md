# LIBERO-PRO and RoboCasa Direct VLA

The `liberopro` and `robocasa` benchmarks load task catalogs on CPU. The
`direct_vla` harness runs each task as one policy episode in a separate
simulator interpreter, with no LLM planner, conversation, tool calls, or token
usage. Results go through Diana's existing Runner, `native_episode` scorer,
ResultStore, and `Artifacts` reader.

**Scope.** Each task runs episode 0 of a fresh simulator. Multi-episode task
streams, resume, parallel samples, other VLA profiles, and planner integration
are not implemented, and a catalog entry is not a claim that the task has been
validated on a real runtime.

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
is not installed there: the worker runs as a plain script. Match the runtime
and assets of the Apollo baseline you compare against.

The policy is an external OpenPI server, started and stopped by the operator.
The worker opens one connection and closes it after the episode.
`policy.checkpoint` and `policy.runtime_version` are recorded as declarations;
they do not prove which weights were loaded. The optional
`policy.expected_server_metadata` mapping must match the server handshake, or
the episode stops before any action.

LIBERO reads its asset paths from `$LIBERO_CONFIG_PATH/config.yaml` (default
`~/.libero`). Point `LIBERO_CONFIG_PATH` at the LIBERO-PRO checkout's config
through `agent.config.environment` when the machine has another LIBERO install.

## Run

Set `LIBEROPRO_PYTHON` or `ROBOCASA_PYTHON` to the simulator interpreter and
`*_POLICY_VERSION` to the deployed model runtime, then:

```bash
python -m alphadiana.cli validate configs/robotics/liberopro_direct.yaml
python -m alphadiana.cli run configs/robotics/liberopro_direct.yaml
```

The RoboCasa example (`configs/robotics/robocasa_direct.yaml`) works the same
way. The same components through the Python API:

```python
import os
import alphadiana as ad

artifacts = ad.runner(
    run_id="liberopro_first_episode", output_dir="results",
    num_samples=1, max_concurrent=1, task_retries=0, redo_all=True,
).compute(
    agent=ad.agent(
        "direct_vla", version="0.1",
        python_executable=os.environ["LIBEROPRO_PYTHON"],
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

`validate` checks the configuration and the interpreter path. Simulator
imports, assets, and the policy connection are checked when the worker starts.

**Task selection.** LIBERO-PRO takes `suites` and `task_indices` (0–9).
RoboCasa takes `task_names` or `task_groups` (`target50`, `atomic_seen`,
`composite_seen`, `composite_unseen`) and `split` (`pretrain` or `target`).
Both take `seed` (default 7). Tasks keep catalog order; unknown or duplicate
selections are rejected. The live runtime must agree with the catalog's task
identity and horizon. LIBERO instructions come from the task's BDDL file and
RoboCasa instructions from the reset observation.

**Runner options.** Every run needs `num_samples: 1`, `max_concurrent: 1`,
`task_retries: 0`, and `redo_all: true`, and both benchmarks need the
`direct_vla` agent with the `native_episode` scorer. Other combinations are
rejected before any worker starts. Rerunning a task starts a new first episode
and keeps earlier attempts in the attempt archive.

## Results

Native success scores 1; reaching the policy horizon scores 0. LIBERO's ten
settling actions do not count toward the horizon, and success or termination
during settling invalidates the episode. Initialization, inference, simulator,
timeout, and cleanup failures are unscored runtime errors that keep their
partial evidence.

`artifact_manifest.files` lists the worker's request, result, action trace,
per-inference policy inputs and predicted chunks, server metadata, and log.
`Artifacts.file()` reopens them offline; nothing is deleted after the run.

## Comparing with Apollo

Use identical first episodes, checkpoint and runtime, assets, instructions,
observation/action conversion, seeding, settling, and horizon. Start a fresh
policy server for every episode on both sides: OpenPI's sampling state advances
with each inference and is not reset between connections. Compare per-step
inputs and actions as well as outcomes, and record invalid or missing cases.
Historical benchmark totals are context, not acceptance targets.

References: Diana [#127](https://github.com/tmlr-group/AlphaDiana/issues/127)
and [#82](https://github.com/tmlr-group/AlphaDiana/pull/82), Apollo
[#585](https://github.com/tmlr-group/AlphaApollo/pull/585) and
[#572](https://github.com/tmlr-group/AlphaApollo/pull/572), and the
[upstream evaluation harness](https://github.com/allenai/vla-evaluation-harness).
