# LIBERO-PRO and RoboCasa Direct VLA

The `liberopro` and `robocasa` benchmarks load task catalogs on CPU and execute
a planner-free policy through the `direct_vla` harness. Results use Diana's
existing Runner, `native_episode` scorer, ResultStore, and `Artifacts` reader.
The execution adapter implements the `Agent` interface without an LLM planner,
conversation, tool calls, or token measurements.

This first implementation supports **episode index 0 in a fresh simulator per
task**. It does not implement a complete sequential rollout stream, resume,
parallel sampling, arbitrary VLA profiles, or agent-planner integration. Catalog
availability is not a claim that every task has passed real-runtime validation.
Real simulator/model validation and the paired Apollo comparison are pending.

## Components and prerequisites

| Component | LIBERO-PRO | RoboCasa365 |
| --- | --- | --- |
| Catalog | 160 tasks, 16 published cells | target50: 18 atomic, 16 seen composite, 16 unseen composite |
| Simulator | LIBERO-PRO source and published BDDL/initial-state assets | RoboCasa365, matching robosuite and kitchen assets |
| Benchmark API | `vla_eval.benchmarks.libero.benchmark.LIBEROBenchmark` | `vla_eval.benchmarks.robocasa365.benchmark.RoboCasa365Benchmark` |
| Initial policy | OpenPI `pi05_libero` | RoboCasa OpenPI fork `pi05_pretrain_human300` |
| Policy result | 10 × 7 action chunk | 50 × 12 action chunk |
| Execution | Up to 5 actions before observing again | Up to 5 actions before observing again |

Use separate simulator Python environments with the `vla_eval`, NumPy and
compatible `openpi_client` packages installed. Match the upstream runtime and
assets used by the chosen Apollo baseline; installing Diana does not install
simulators or download model weights. The two benchmarks require different
simulator/model stacks, even though both policy clients use a websocket.
The worker runs its packaged source directly in the selected interpreter, so
the simulator interpreter does not need Diana's analysis dependencies.

The initial adapter uses OpenPI's wire and policy contracts. OpenPI is not an
additional planner or a mandatory dependency in the host Diana environment.
Other inference implementations need an explicit compatible adapter.

Start each external model service independently with the appropriate checkpoint,
normalization assets and version. The worker closes its connection, not the
operator-owned model server. `policy.checkpoint` and `runtime_version` are
operator declarations; they do not verify the loaded weights. An optional
`policy.expected_server_metadata` mapping checks the expected fields against
the service handshake. A mismatch stops before environment actions.

## Select tasks and run

Set `LIBEROPRO_PYTHON` or `ROBOCASA_PYTHON` to the simulator interpreter's absolute
path and the corresponding `*_POLICY_VERSION` to the deployed model-runtime
version. Configure device visibility in the launch environment after checking
available resources. The example ports assume independently started services.

```bash
python -m alphadiana.cli validate configs/robotics/liberopro_direct.yaml
python -m alphadiana.cli run configs/robotics/liberopro_direct.yaml

python -m alphadiana.cli validate configs/robotics/robocasa_direct.yaml
python -m alphadiana.cli run configs/robotics/robocasa_direct.yaml
```

Validation checks the host configuration and executable path; simulator imports,
assets and the policy connection are checked by the isolated worker at startup.

LIBERO-PRO selection uses `suites` and `task_indices`. RoboCasa uses either
`task_names` or `task_groups` (`target50`, `atomic_seen`, `composite_seen`,
`composite_unseen`), plus `split: pretrain` or `target`. Catalog order is stable.
Unknown tasks, duplicate selections and `episode_index` values other than zero
are rejected. The live runtime must agree with the catalog's task identity and
horizon. LIBERO policy instructions come from the actual task BDDL language;
RoboCasa instructions come from the reset observation.

All examples require `num_samples: 1`, `max_concurrent: 1`, `task_retries: 0`,
and `redo_all: true`. Both datasets require `direct_vla` with `native_episode`;
CLI and Python API validation reject other agent/scorer combinations before
starting a runtime or creating results. Each invocation reruns its selected first
episodes and
preserves earlier attempt records. It must not be described as partial-stream
continuation. A fresh simulator does not reset an external model service's random
state; establish matching policy initialization and request order for comparisons.

The same components work through the current Python API:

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
    print(artifacts.file(record, "native_episode.json"))
```

## Results and failure behavior

Native success produces score 1; a healthy run exhausting its policy horizon
produces score 0. Initialization, inference, simulator, deadline and cleanup
failures remain unscored runtime failures, with retained partial evidence.
The worker stops immediately on success within a predicted action chunk.
LIBERO's ten settling actions are separate from its policy-action budget.
An already-successful initial state, or success/termination during settling,
invalidates the episode before policy inference. Completed settling steps remain
in the partial trace. The host reclaims the worker process group on every exit,
including descendants left behind by a completed leader; cleanup errors also
remain unscored.

`artifact_manifest.files` names the native summary, action trace, policy input
arrays, full predicted chunks and worker log. These files live under the run's
artifact directory and are retained by the existing attempt archive. No native
files are deleted at completion. `Artifacts.file()` reopens them offline.

For Apollo comparison, first confirm its current runnable Direct configuration.
Use identical selected first episodes, checkpoint/runtime, assets, instructions,
observation/action conversion, seeding, settling and horizon. Run both routes
as fresh one-task invocations with matched service initialization; do not take
the Apollo reference from the middle of a multi-task random stream. Record every outcome, including invalid
or missing cases. Compare fixed-input boundaries as well as complete episode
results; similar success rates alone do not establish correct integration.
Historical full benchmark scores are contextual references, not acceptance targets.

References: Diana [#127](https://github.com/tmlr-group/AlphaDiana/issues/127)
and [#82](https://github.com/tmlr-group/AlphaDiana/pull/82), Apollo
[#585](https://github.com/tmlr-group/AlphaApollo/pull/585) and
[#572](https://github.com/tmlr-group/AlphaApollo/pull/572), and the
[upstream evaluation harness](https://github.com/allenai/vla-evaluation-harness).
