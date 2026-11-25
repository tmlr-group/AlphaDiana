# General RoboDojo baselines

Design: [#331](https://github.com/tmlr-group/AlphaDiana/issues/331).
Pi directly controls RoboDojo's dual-arm robot through a generic interface:
no VLA, no perception models, no motion primitives and no domain tools. Runs use
the frozen Fast subset (`robodojo_fast10_v1`, #335) and the concurrent,
infrastructure-aware `apollo_robotics` route (#333).

## How a run is wired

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
behave exactly as for `apollo_robotics`. Infrastructure-invalid reasons added
by this agent:

| Reason | Meaning |
|---|---|
| `agent_failed` | Pi itself failed, for example a provider error |
| `served_interface` | The recipe grants a tool set other than the generic one; Pi never starts |
| `endpoint_timeout` | Apollo did not publish the episode within `endpoint_timeout` |

On the `vllm` endpoint, a counted prompt that still exceeds the 131,072-token
context window with shared compaction enabled is not infrastructure. Pi stops
with `context_exhausted_after_compaction`, and the episode is scored from its
native evidence as a valid failure (#332). `metadata.pi.context_exhaustion`
records the prompt count, the window and the compaction settings. Tokenizer
HTTP errors are still retried and then reported as `agent_failed`, and so is an
overflow while Pi summarizes for compaction. The `api` endpoint has no
`/tokenize`, so a provider-side context error there is still `agent_failed`.

## Interface and modes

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

The pi-coding container runs with `--network=none`. It reaches only two host
services, through unix sockets mounted at `/diana-sockets`. One is a per-task
model proxy, which holds the model key and forwards only chat completions and
`/tokenize` for a random per-task token. The other is the task's tool session,
which listens only on host loopback. The container never holds the model key,
and `bash` can reach neither the internet nor other host services. Pi writes
its JSONL events to a host-mounted trace (`/diana-trace`), so a Pi run stopped
when its episode ends still keeps its trajectory and token usage in the record.
`metadata.pi.model_proxy` counts the proxied and refused requests.

Both modes share the robot tool schemas, `DEFAULT_SYSTEM_PROMPT`,
`reasoning: medium` and the image window. Only the newest 4 image-bearing
messages keep their pixels in each model request. Tool receipts store result
digests instead of images.

### Turns without a tool call

If the model ends a turn without a tool call (for example, reasoning only) while
the episode is still running, the Pi extension sends one neutral follow-up:
"The robot episode is still running. Continue acting with the robot tools, and
call finish when the task is done or you cannot make further progress." It does
this at most `tool_session.continue_nudges` times in a row (default 5). A tool
call resets the count. Every nudge is recorded in the tool-session receipt
(`continue_nudges`), and the record keeps the count in `metadata.pi`. After the
limit, or once the episode has ended, Pi may stop. Apollo then closes the episode
as an agent stop, which is a scored failure.

Apollo's own agent methods treat such turns the same way: a native-runtime
text-only turn uses one turn of the budget and the loop continues; an external
Pi gets a public lifecycle follow-up; the Codex app server gets up to 3
"episode unfinished, continue" continuations.

### Pi version

Both modes run Diana's pinned Pi, the version in
`alphadiana/harness/_native/deploy/package-lock.json`. The `pi-coding` image is
built from that lock. In `llm-tools` mode, `pi_bin --version` must report the
same version, or setup fails. Install it with
`npm ci --ignore-scripts --omit=dev` from a copy of `package.json` and
`package-lock.json`, or copy `/opt/pi` out of the image. Each record carries
`metadata.general_baseline.pi` (runtime, version, and the image for Podman).

## Writing a Fast campaign

```bash
python -m alphadiana.integrations.apollo.robodojo_fast10_general \
  --method /path/to/AlphaApollo/examples/robotics/configs/runs/robodojo_general_served.yaml \
  --root /path/to/prepared --python "$APOLLO_PYTHON" --output fast10-general \
  --gpus 0,1 --per-gpu 3 --stagger-s 180          # optional gpu_slots
alphadiana run fast10-general/llm-tools/experiment.yaml
alphadiana run fast10-general/pi-coding/experiment.yaml
```

The generator writes the following:
- One frozen recipe per Fast case under `recipes/`, shared by both modes.
- One experiment per mode. `max_concurrent` equals the number of slots, or 1
  without `--gpus`.
- `method.json`, recording the method recipe's digest.

`--case-ids build_tower__standard__g1__l0` selects some cases, for example
for a smoke run. `--modes llm-tools` writes only one mode.
`--reportable --rd-setup-result PATH` enables the reporting gate. Prepare the
dataset with `prepare_robodojo.prepare(..., eval_seed=1, fast=True,
dataset_name="robodojo_fast10")`.

## Variables

Diana expands the experiment's `${VAR}` references when it loads it, so the
written files contain no credentials:

| Variable | Meaning |
|---|---|
| `PI_BIN`, `PI_PROCESS_ROOT` (llm-tools) | The Pi executable and an owned mode-0700 work directory |
| `PI_IMAGE` (pi-coding) | The Pi Podman image, as an immutable digest |
| `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` | The model endpoint |

The Apollo worker also needs the robotics variables that its recipe reads:
- `APOLLO_ROBODOJO_CHECKOUT`, `ALPHAAPOLLO_ROBODOJO_DATASET`,
  `ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT`, `ALPHAAPOLLO_ROBOTICS_RUN_DIR` and
  `APOLLO_ROBODOJO_WORKER_LAUNCHER`.
- `APOLLO_ROBODOJO_CHECKPOINT_SHA256` for the shared VLA service. That service
  listens on port 18830, and the operator starts it once per host (see
  AlphaApollo `docs/guides/robodojo-shared-vla.md`).

Diana sets `ALPHAAPOLLO_SERVED_AGENT_DIR` and `ALPHAAPOLLO_SERVED_MODEL_LABEL`
(`diana-pi:<mode>:<model>`) itself.

Model endpoints:

| Model | `OPENAI_BASE_URL` | `OPENAI_MODEL_NAME` |
|---|---|---|
| Qwen on A800/A100 | `http://127.0.0.1:19400/v1` (model-gateway) | `qwen3.8-27b-fp8` |
| Qwen on RTX 3090 hosts | `http://127.0.0.1:14080/v1` (Desktop gateway) | `qwen3.8-27b-fp8` |
| GPT | the OpenAI-compatible endpoint you use | for example `gpt-6-astra` |
| DeepSeek | the DeepSeek OpenAI-compatible endpoint | the DeepSeek chat model |

Keys come from your own credential sources. Never write them into a file.
