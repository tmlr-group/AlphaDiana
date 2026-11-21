# Optional Apollo adapter

`adapter.py` owns Diana's Apollo integration. It uses Apollo's installed public
execution API, importing the optional provider only during setup/validation.
`from alphadiana.integrations.apollo import ApolloAgent` is the canonical import;
`alphadiana.integrations.apollo.adapter` is an exact module alias for existing clients.

Diana's base installation, other agents, data/scoring and capture readers do not
require Apollo. No sibling checkout, editable provider, submodule or private
Apollo implementation is used. Missing/incompatible providers retain the existing
explicit errors. Provider artifacts must belong to the approved offline
combination; the structural move does not change the execution wire contract.

## LIBERO-Pro robot episodes

`ApolloRoboticsAgent` (`apollo_robotics`, version `robotics-api.v1`) is a separate
adapter for native robot tasks. Pair it with `apollo_robotics_episode`, not the
Direct VLA `native_episode` scorer or the text-only `apollo` adapter. The base
Diana import still does not import Apollo or start a simulator.

The adapter requires `python_executable`, a `config_paths` mapping from Diana
task IDs to absolute Apollo recipe paths, and an explicit finite `timeout` in
seconds. Use one sample, serial execution, zero task retries and `redo_all=true`.
The child interpreter must contain the installed compatible Apollo provider.
Its public robotics API must expose `read_robotics_episode_plan` and
`read_episode`; incompatible providers fail before live execution.

Each frozen recipe must describe exactly one episode with an agent driver,
no ensemble, no memory and no resume. It uses Diana-prepared, integrity-checked
dataset inputs. Before starting resources, the child checks the planned suite,
task, simulator seed, rollout, initial state, horizon and BDDL/initial-state
hashes against Diana's scheduled task. This LIBERO-Pro port uses ten settling
steps, ten predicted actions and five replan steps. Planner identity, tools,
compaction and model-serving settings remain explicit recipe/runtime inputs.

Diana launches an owned subprocess using its existing native-process lifecycle;
the explicit deadline covers configuration and execution, followed by bounded
process-group cleanup. An invocation marker also reclaims same-user detached
descendants on supported native-process hosts; install `alphadiana[native-process]`.
This is
process ownership, not a filesystem sandbox. Worker errors and timeouts retain
partial artifacts and cannot become native scored zeros. Scoring and offline
rescoring reopen Apollo's validated plan and episode evidence, including their
identity/digest checks. They do not trust the planner's answer, regenerate a
trajectory, accept fake-backend evidence, or change native success predicates.
Valid native failures retain score zero; system-invalid executions stay unscored.
The caller may additionally report scheduled-case aggregates, with invalid cases
kept identifiable in that separate accounting layer.

For an independently seeded LIBERO-Pro episode at state `s`, bind the Apollo
recipe to `profile.simulator_seed: s`, `profile.numpy_seed: s`,
`profile.rollouts_per_task: 3`,
`profile.task_stream_start: s`, and explicit `coverage.rollouts: [s]`. Diana's
`initial_state_start: s` with `episodes_per_task: 1` must agree with the
resulting native plan. A seed alone does not select a native initial state.
The adapter checks the plan before execution and again during scoring; it
does not replay a discarded prefix or weaken the default contiguous stream
contract.

## RoboCasa robot episodes

The same `apollo_robotics` / `apollo_robotics_episode` pair accepts one fresh
RoboCasa episode per task. Diana binds the prepared task name/index, scene split,
simulator seed, exact RoboCasa/robosuite revisions and per-task step budget to
Apollo's plan before execution. RoboCasa uses rollout 0, no settling actions,
50×12 policy predictions and at most five actions before replanning. It reads
the instruction sampled by the environment; a catalog name is not a replacement
for that instruction.

For the issue647 legacy subset, select the catalog explicitly:

```python
data = ad.dataset(
    "robocasa", task_names=["OpenCabinet"], seed=s, episodes=1,
    source_revision="921c9a5736a8d0ea5589657898aadcfa55a6a195",
    split="target", extra_episode_steps=1000,
)
```

Prepare the matching Apollo dataset with the same source revision, scene split
and extra steps. The Apollo recipe must select exactly that task and rollout 0,
use an agent driver and a real RoboCasa backend, and keep cross-episode memory disabled.
The adapter rejects mismatched scenes, versions, horizons and action protocols.
The ordinary text adapter cannot substitute for this path. Contract validation
and simulator/model qualification remain separate evidence.

## RoboDojo native cases

`robodojo` reads the integrity-checked `prepare_robodojo` output and frozen
`private/robodojo_panel.json`. Select its preparation `root`, `dataset_name`
(default `robodojo_panel60`), `dataset_version` (default `v1`), and optional
`task_indices`. Each task is one fresh layout-zero case in that dataset's
evaluation group. Prepare groups 0/1/2 separately; the group, simulator
initialization seed, policy seed and selected layout are distinct identities.
The full 60-row prepared panel is checked before selecting layout-zero tasks.

Use `apollo_robotics` / `apollo_robotics_episode` for an Apollo agent recipe
(including Pi-backed recipes), or `apollo_direct_vla` /
`apollo_direct_vla_episode` for a planner-free Direct recipe. Both call Apollo's
public planning/execution/readback API; Direct never invokes a planner. Each
recipe must select the same prepared task and rollout zero, a real RoboDojo
backend, no memory, no ensemble and fresh serial execution. The child checks
the exact panel/case/source, evaluation group, native horizon plus any explicit
step extension, prediction horizon 50 and replan interval 10 before resources
start. Native layout skips and their evidence remain owned by Apollo's worker.

```python
result = ad.runner(redo_all=True, task_retries=0, max_concurrent=1).compute(
    data=ad.dataset("robodojo", root="/path/to/prepared", task_indices=[5, 6, 8, 9]),
    agent=ad.agent("apollo_direct_vla", version="robotics-api.v1",
        python_executable="/path/to/installed/provider/bin/python", timeout=None,
        config_paths={"PREPARED_TASK_UID": "/path/to/that-case.yaml"}),
    scorer=ad.scorer.create("apollo_direct_vla_episode"),
)
```

`apollo_robotics_replay` / `apollo_robotics_replay_episode` run Apollo's
model-free `replay` driver (recipe `examples/robotics/configs/runs/robodojo_replay.yaml`)
to check that this entry leaves a recorded trace's scene, steps and native verdict
unchanged; compare its worker records with Apollo's `replay_compare` tool. It is a
diagnostic, not a method result.

Supply one frozen recipe per selected task UID. Direct accepts `timeout=None`
for a protocol with no episode wall-clock cap; its inference/startup budgets
remain in the Apollo recipe. Agent recipes retain the finite deadline contract.
RoboDojo's native cameras/state, server-owned transforms, model warmup and
continuous grippers remain unchanged. A selected-case diagnostic regression
does not establish a full official benchmark score or promote incomplete model
provenance. Native/model installation and GPU acceptance must run separately.

### RoboDojo Fast subset

`robodojo_fast10_v1` freezes the ten Fast cases: layout group 1, tasks
arrange_largest_number, classify_objects, build_tower, fold_clothes and
cover_blocks, layouts 0 and 1, each the verbatim official case. Prepare it with
`prepare_robodojo.prepare(native_checkout=..., eval_seed=1, fast=True,
dataset_name="robodojo_fast10")`. Every case is one fresh episode at its exact
layout: a native replacement layout is an error, and an agent episode must run
under Apollo's 6000 s episode clock.

- Direct VLA: `configs/robotics/robodojo_fast10_direct.yaml` (`panel: fast10`)
  with Apollo's `robodojo_fast10_direct.yaml` recipe. Fast decoding is
  pre-registered as predict 50, execute 10.
- Diagnostic only: `robodojo_fast5x50_officialloop_v1` is the five Fast tasks'
  complete official group-1 streams (rollouts 0..49 with random variants, 250
  cases), decoded by the official Pi0.5 client loop (execute all 50). It is the
  Direct VLA gate's per-task check against `rd-sim eval <task> native 1`, runs
  only through `apollo_direct_vla`, and is never the Fast control. Prepare it
  with `official_loop=True` and write its experiment with
  `--agent apollo_direct_vla` and Apollo's
  `robodojo_fast5x50_direct_officialloop.yaml` method recipe. Execute each
  variant in catalog order from layout zero. Diana records the admitted cursor
  and selected native layout, then starts the next rollout at the selected
  layout plus one. A missing predecessor or unverified reset stops that stream.
- Apollo agent: write the ten per-case recipes and the experiment from one
  method recipe, then run it (`case_ids` selects a subset):

```bash
python -m alphadiana.integrations.apollo.robodojo_fast10 \
  --method /path/to/apollo/robodojo_fast10_agentic.yaml \
  --root /path/to/prepared --python /path/to/provider/bin/python --output fast10-agent
alphadiana run fast10-agent/experiment.yaml
```
