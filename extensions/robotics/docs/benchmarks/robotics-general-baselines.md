# General RoboDojo baselines

The general baselines answer one question: how far does a general agent get on
the same robot tools and infrastructure as our method, without our method?

- They run the same Apollo episodes, model settings and clocks as the RoboDojo
  default (AlphaApollo toolset `robodojo_programs`), and differ from it only in
  the tools granted and the prompt sections.
- Runs use the frozen Fast subset (`robodojo_fast10_v1`) through the
  `apollo_robotics` route.
- A served-relay setup, where Pi drives six low-level tools through Diana, is
  available as an optional lower bound; see
  [Low-level direct control](#low-level-direct-control-optional-lower-bound).

## Vanilla model and Pi coding agent

### Running a Fast campaign

Use the same robot and model environment as the default (Pi login or endpoint,
`ALPHAAPOLLO_*` and `APOLLO_ROBODOJO_*` variables), and an AlphaApollo checkout
that has the `robodojo_general` toolset and accepts `workspace: null`.

```bash
BASELINES=$(python -c 'from alphadiana.integrations.apollo import robodojo_fast10 as r; print(r.GENERAL_BASELINES)')
for mode in vanilla pi_coding; do
  python -m alphadiana.integrations.apollo.robodojo_fast10 \
    --method "$BASELINES/robodojo_general_${mode}_gpt.yaml" \
    --root /path/to/prepared --python "$APOLLO_PYTHON" \
    --output "fast10-general-${mode}-gpt"
  alphadiana run "fast10-general-${mode}-gpt/experiment.yaml"
done
```

- `--method` selects the baseline; use the recipes without `_gpt` for the Qwen
  arm.
- The generator's interpreter must import matching Diana Robotics and
  AlphaApollo packages. `--python` selects the episode worker; it does not
  supply generator dependencies.
- This writer emits a serial experiment without `gpu_slots`. For a campaign
  with GPU slots, keep the comparison campaign's `gpu_slots` and
  `max_concurrent` settings in every generated experiment.

### What is ours and what is shared

Skills, the VLA, perception-model tools and workflows belong to our method.
Everything else in the default is shared infrastructure that a general baseline
may use.

| Part of the default | Owner | In the baselines |
|---|---|---|
| Robot tools `observe`, `locate`, `move`, `grasp`, `release`, `wait`, `finish`: descriptions, schemas, execution (base toolset) | shared | yes, identical |
| `locate` by multi-view clicks and calibrated triangulation (no learned perception model) | shared | yes |
| Workspace tools `read`, `bash`, `edit`, `write`; `robot` module; `robot_cli` relay (32 actions per bash call, stop after a failed grasp or move) | shared | Pi coding agent only |
| Prompt sections "Robot and scene", "Work from evidence", "Locate", "Recover", "Finish" | shared | yes, word for word |
| "Workspace and programs": the workspace, heredoc programs, the `robot` interface, the relay's stop | shared | Pi coding agent only |
| "Workspace and programs": when to run operations as one program, where to end it, what to check in it | ours (workflow) | no |
| "Pick, carry, place" procedure and the default's line splitting it into two programs | ours (workflow) | no |
| Skills (`pick_and_place`, staged and measured skills) | ours | no (the toolset refuses skills) |
| `vla_act` | ours | no |
| Perception-model locate variants (single-view MoGe-2, L2; `locate_objects`, L6) | ours | no |
| Math workflow, subgoal verification | ours | no |
| Model, thinking, sampling, context, image window, compaction, continuation, clocks, calibration, image frame, tool timeout | shared | yes, identical |

"Work from evidence" and "Recover" are kept as general agent-behaviour rules.
This is a boundary choice, not a measured result. To move them to our side, add
a second general toolset in AlphaApollo whose prompt also leaves them out, and
point the recipes at it.

### Modes

| Mode | Tools | Prompt sections |
|---|---|---|
| Vanilla model | the seven robot tools only, one robot call per tool call; no workspace, no programs | opening, Robot and scene, Work from evidence (with the record-keeping line), Locate, Recover, Finish |
| Pi coding agent | the seven robot tools, `read`, `bash`, `edit`, `write`, `robot_cli` (32 actions per bash call) | opening, Robot and scene, Work from evidence, Locate, Workspace and programs (mechanics only), Recover, Finish |

Both use AlphaApollo toolset `robodojo_general`: the default's tools,
descriptions and execution, with a prompt built by AlphaApollo (a toolset owns
its prompt and refuses a configured one).

- Without the general tools, the prompt is the base toolset's robot-only prompt
  without "Pick, carry, place".
- With them, it is the default's prompt without "Pick, carry, place" and with
  this "Workspace and programs" section:

```text
## Workspace and programs
- The working directory is /workspace. You can write only under notes/ and
  scripts/. There is no network.
- Use read to examine files instead of cat or sed. Use write only for new files or
  complete rewrites. Use edit for targeted changes.
- Use bash for file operations like ls, grep and find, and to run programs. Run a
  short program in the same call, without a file:
    python - <<'EOF'
    from robot import move, grasp
    ...
    EOF
  Save a program under scripts/ only when you will run it again.
- In a program, `from robot import observe, locate, move, grasp, release, wait`
  gives functions with the same keyword arguments as the tools of the same names.
  [... the rest of the default's interface bullet ...]
- A program sees numbers, not images. When it returns you get what it printed and
  the newest camera images.
- A program is stopped after the first grasp without contact or the first move that
  ends unreachable or stalled more than 1.5 cm from its target.
```

### Method recipes

Diana owns four Apollo method recipes in
[`general_baselines/`](../../src/alphadiana_robotics/_diana/integrations/apollo/general_baselines/).
Each inherits an AlphaApollo default recipe and changes only the toolset,
`execution.run_id` and, for the Vanilla model, the grant:

| Recipe | Inherits | Changes |
|---|---|---|
| `robodojo_general_vanilla_gpt.yaml` | `robodojo_default_toolset_gpt.yaml` | toolset; `run_id`; tools = seven robot tools; `driver.options.workspace: null` |
| `robodojo_general_pi_coding_gpt.yaml` | `robodojo_default_toolset_gpt.yaml` | toolset; `run_id` |
| `robodojo_general_vanilla.yaml` (Qwen) | `robodojo_default_toolset.yaml` | as the GPT Vanilla recipe |
| `robodojo_general_pi_coding.yaml` (Qwen) | `robodojo_default_toolset.yaml` | toolset; `run_id` |

Inherited settings:

| Arm | Model settings |
|---|---|
| GPT | `gpt-6.1-terra`, thinking `low`, no sampling, no context limit |
| Qwen | default Qwen settings: thinking `medium`, `thinking_token_budget` 1536, 131072-token context, temperature 1, top_p 0.95, seed 0 |
| Both | 2 + 6 image window, JPEG images, compaction 16384/20000, `continue_limit` 2, fast10_v1, the 6000 s clock, calibration, the upright image frame, the 120 s tool timeout |

`tests/unit/integrations/test_robodojo_general_baselines.py` composes each
recipe and its default and fails if anything else differs.

The Fast writer puts AlphaApollo's `examples/robotics/configs/runs` (from the
installed checkout) after the method's own directory on each case recipe's
search path, so a method recipe outside AlphaApollo can inherit its recipes.
`method.json` records that search path.

## Low-level direct control (optional lower bound)

Pi directly controls RoboDojo's dual-arm robot through a generic interface: no
VLA, no perception models, no motion primitives, no domain tools, and none of
the default's robot tools. It is a lower bound on what direct low-level control
reaches, not the general baseline above. Runs use the frozen Fast subset
(`robodojo_fast10_v1`) and the concurrent `apollo_robotics` route.

### Writing a Fast campaign

```bash
python -m alphadiana.integrations.apollo.robodojo_fast10_general \
  --method /path/to/AlphaApollo/examples/robotics/configs/runs/robodojo_general_served.yaml \
  --root /path/to/prepared --python "$APOLLO_PYTHON" --output fast10-general \
  --gpus 0,1 --per-gpu 3 --stagger-s 180          # optional gpu_slots
alphadiana run fast10-general/llm-tools/experiment.yaml
alphadiana run fast10-general/pi-coding/experiment.yaml
```

Prepare the dataset with `prepare_robodojo.prepare(..., eval_seed=1, fast=True,
dataset_name="robodojo_fast10")`.

| Flag | Meaning |
|---|---|
| `--method` (required) | The served method recipe, `robodojo_general_served.yaml` |
| `--root`, `--python`, `--output` (required) | Prepared dataset root, episode-worker interpreter, output directory |
| `--dataset-name` | Prepared dataset name (default `robodojo_fast10`) |
| `--modes` | Modes to write, e.g. `--modes llm-tools` (default: both) |
| `--case-ids` | Comma-separated Fast case IDs, e.g. `build_tower__standard__g1__l0` for a smoke run (default: all ten) |
| `--gpus`, `--per-gpu`, `--stagger-s`, `--worker-port-base` | Optional `gpu_slots`: host GPU indices, seats per GPU (default 1), start stagger (default 180 s), first worker port (default 19200) |
| `--endpoint` | `vllm` (default; servers with `/tokenize`) or `api` (hosted providers) |
| `--max-output-tokens` | For `api` endpoints: the largest output the provider accepts |
| `--reportable --rd-setup-result PATH` | Enable the reporting gate |

The generator writes:

- One frozen recipe per Fast case under `recipes/`, shared by both modes.
- One experiment per mode. `max_concurrent` equals the slot count capped by the
  number of selected cases, or 1 without `--gpus`.
- `method.json`, recording the method recipe's digest.

### How a run is wired

`apollo_robot_pi` is `apollo_robotics` with one difference: while Apollo's
worker runs the episode, Diana runs Pi against it. For each Fast case:

1. Diana starts Apollo's worker with that case's frozen recipe. The recipe
   inherits AlphaApollo's `examples/robotics/configs/runs/robodojo_general_served.yaml`,
   which provides the fast10 profile (predict 50, execute 10), the 6000 s
   episode clock started before environment initialization, the shared
   external VLA service, and the `served` external agent. Apollo records the
   native evidence and launches no agent or prompt of its own. The RoboDojo
   worker needs a policy endpoint even though `vla_act` is not granted, so
   every episode attaches to the one operator-owned VLA service.
2. When the episode is ready, Apollo publishes an endpoint into a private
   directory. Diana then starts Pi with a task MCP session whose only server is
   Apollo's `served_relay`. The relay serves exactly the six granted tools.
3. Pi receives only the public instruction that the environment authored. The
   Diana task text, which names the task and its layout group, is not
   forwarded. The environment's deadline plus 60 s bounds Pi.
4. When Pi stops, Diana writes the stop report and Apollo closes the episode.
   The score comes from the verified native evidence (`apollo_robotics_episode`),
   the same reader that scores the Apollo agent methods.

GPU slots, infrastructure-invalid outcomes, attempts and `reportable: true`
behave exactly as for `apollo_robotics`. Infrastructure-invalid reasons added by
this agent:

| Reason | Meaning |
|---|---|
| `agent_failed` | Pi itself failed, for example a provider error |
| `served_interface` | The recipe grants a tool set other than the generic one; Pi never starts |
| `endpoint_timeout` | Apollo did not publish the episode within `endpoint_timeout` (default 1800 s) |

Context exhaustion:

- On the `vllm` endpoint, a counted prompt that still exceeds the 131,072-token
  context window with shared compaction enabled is not infrastructure. Pi stops
  with `context_exhausted_after_compaction`, and the episode is scored from its
  native evidence as a valid failure. `metadata.pi.context_exhaustion` records
  the prompt count, the window and the compaction settings.
- Tokenizer HTTP errors are retried and then reported as `agent_failed`; so is
  an overflow while Pi summarizes for compaction.
- The `api` endpoint has no `/tokenize`, so a provider-side context error there
  is `agent_failed`.

### Interface and modes

| Tool | Purpose |
|---|---|
| `view_env_state` | Measured state of each arm (EEF pose, joints, gripper) and the step budget |
| `view_camera_meta` | Camera intrinsics and extrinsics (RGB plus calibration; no simulator depth) |
| `inspect_image` | Current camera images |
| `review_history` | Earlier public observations of this episode |
| `control_arm` | Absolute dual-arm EEF targets with the gripper, 1–10 native steps per call |
| `finish` | Advisory stop; the environment decides success |

| Mode | Pi built-in tools | Pi runtime |
|---|---|---|
| `llm-tools` | none | `process` (`PI_BIN`, `PI_PROCESS_ROOT`) |
| `pi-coding` | `read`, `bash`, `edit`, `write` | Podman only (`PI_IMAGE`), so Pi cannot see host files such as RoboDojo sources |

Both modes share the robot tool schemas, `DEFAULT_SYSTEM_PROMPT`,
`reasoning: medium` and the image window. Only the newest 4 image-bearing
messages keep their pixels in each model request. Tool receipts store result
digests instead of images.

**`pi-coding` isolation.**

- The container runs with `--network=none` and reaches only two host services,
  through unix sockets mounted at `/diana-sockets`:
  - a per-task model proxy, which holds the model key and forwards only chat
    completions and `/tokenize` for a random per-task token;
  - the task's tool session, which listens only on host loopback.
- The container never holds the model key, and `bash` can reach neither the
  internet nor other host services. `metadata.pi.model_proxy` counts the
  proxied and refused requests.
- Pi writes its JSONL events to a host-mounted trace (`/diana-trace`), so a Pi
  run stopped when its episode ends still keeps its trajectory and token usage
  in the record.

#### Turns without a tool call

If the model ends a turn without a tool call (for example, reasoning only) while
the episode is still running, the Pi extension sends one neutral follow-up:

> The robot episode is still running. Continue acting with the robot tools, and
> call finish when the task is done or you cannot make further progress.

- It does this at most `tool_session.continue_nudges` times in a row
  (default 5). A tool call resets the count.
- Every nudge is recorded in the tool-session receipt (`continue_nudges`), and
  the record keeps the count in `metadata.pi`.
- After the limit, or once the episode has ended, Pi may stop. Apollo then
  closes the episode as an agent stop, which is a scored failure.

Apollo's own agent methods treat such turns the same way: a native-runtime
text-only turn uses one turn of the budget and the loop continues; an external
Pi gets a public lifecycle follow-up; the Codex app server gets up to 3
"episode unfinished, continue" continuations.

#### Pi version

Both modes run Diana's pinned Pi, the version in
`alphadiana/harness/_native/deploy/package-lock.json`.

- The `pi-coding` image is built from that lock.
- In `llm-tools` mode, `pi_bin --version` must report the same version, or setup
  fails. Install it with `npm ci --ignore-scripts --omit=dev` from a copy of
  `package.json` and `package-lock.json`, or copy `/opt/pi` out of the image.
- Each record carries `metadata.general_baseline.pi` (runtime, version, and the
  image for Podman).

### Variables

Diana expands the experiment's `${VAR}` references when it loads it, so the
written files contain no credentials:

| Variable | Meaning |
|---|---|
| `PI_BIN`, `PI_PROCESS_ROOT` (llm-tools) | The Pi executable and an owned mode-0700 work directory |
| `PI_IMAGE` (pi-coding) | The Pi Podman image, as an immutable digest |
| `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` | The model endpoint (any OpenAI-compatible server, e.g. a Qwen server such as `qwen3.8-27b-fp8` with `--endpoint vllm`, or a hosted GPT or DeepSeek model with `--endpoint api`) |

The Apollo worker also needs the robotics variables that its recipe reads:

- `APOLLO_ROBODOJO_CHECKOUT`, `ALPHAAPOLLO_ROBODOJO_DATASET`,
  `ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT`, `ALPHAAPOLLO_ROBOTICS_RUN_DIR` and
  `APOLLO_ROBODOJO_WORKER_LAUNCHER`.
- `APOLLO_ROBODOJO_CHECKPOINT_SHA256` for the shared VLA service. That service
  listens on port 18830, and the operator starts it once per host (see
  AlphaApollo `docs/guides/robodojo-shared-vla.md`).

Diana sets `ALPHAAPOLLO_SERVED_AGENT_DIR` and `ALPHAAPOLLO_SERVED_MODEL_LABEL`
(`diana-pi:<mode>:<model>`) itself. Keys come from your own credential sources;
never write them into a file.
