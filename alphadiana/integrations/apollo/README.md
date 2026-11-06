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
