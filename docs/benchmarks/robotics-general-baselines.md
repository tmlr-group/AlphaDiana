# General RoboDojo baselines

Design: [#331](https://github.com/tmlr-group/AlphaDiana/issues/331).
Pi directly controls RoboDojo's dual-arm robot through a generic interface:
no VLA, no perception models, no motion primitives and no domain tools.

## How a run is wired

`apollo_robot_pi` runs each task as follows:

1. It starts Apollo's robotics worker with the frozen recipe
   `examples/robotics/configs/runs/robodojo_general_served.yaml` (AlphaApollo).
   That recipe selects Apollo's `served` external agent. Apollo starts the
   environment and its 6000 s episode clock before environment initialization.
   It records native evidence and launches no agent or prompt of its own.
2. When the episode is ready, Apollo publishes an endpoint into a private task
   directory. Diana then starts Pi with a task MCP session. The session's only
   server is Apollo's `served_relay`, which serves exactly the six granted tools.
3. Pi receives only the public instruction that the environment authored. The
   Diana task text, which names the task and its layout group, is not forwarded.
4. When Pi stops, Diana writes the stop report. Apollo then closes the episode.
   The score comes from the verified native evidence (`apollo_robotics_episode`),
   the same reader that scores the Apollo agent methods.

If Pi itself fails (for example, a provider error), the record is a runtime
error, not a measured task failure. If Apollo's recipe grants any tool set other
than the generic one, the task fails before Pi starts.

## Interface and modes

| Tool | Purpose |
|---|---|
| `view_env_state` | Measured state of each arm (EEF pose, joints, gripper) and the step budget |
| `view_camera_meta` | Camera intrinsics and extrinsics (RGB plus calibration; no simulator depth) |
| `inspect_image` | Current camera images |
| `review_history` | Earlier public observations of this episode |
| `control_arm` | Absolute dual-arm EEF targets with the gripper, 1–10 native steps per call |
| `finish` | Advisory stop; the environment decides success |

| Mode | Config | Pi built-in tools | Runtime |
|---|---|---|---|
| `llm-tools` | `configs/robotics/robodojo_general_llm_tools.yaml` | none | `process` |
| `pi-coding` | `configs/robotics/robodojo_general_pi_coding.yaml` | `read`, `bash`, `edit`, `write` | Podman only, so Pi cannot see host files such as RoboDojo sources |

Both modes use the same robot tool schemas, system prompt, `reasoning: medium`,
and image window. Only the newest 4 image-bearing messages keep their pixels
in each model request. Tool receipts store result digests instead of images.

## Variables

| Variable | Meaning |
|---|---|
| `APOLLO_PYTHON` | Absolute interpreter with AlphaApollo, AlphaCore and the RoboDojo provider installed |
| `APOLLO_GENERAL_RECIPE` | Absolute path to a per-task recipe that inherits `robodojo_general_served.yaml` |
| `ROBODOJO_TASK_UID`, `ROBODOJO_PREPARED_ROOT` | The prepared task and its preparation root |
| `PI_BIN` and `PI_PROCESS_ROOT` (llm-tools) / `PI_IMAGE` (pi-coding, immutable digest) | The Pi executable and an owned mode-0700 work directory, or the Pi image |
| `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` | The model endpoint |

The Apollo worker also needs the robotics variables that its recipe reads:
`APOLLO_ROBODOJO_CHECKOUT`, `ALPHAAPOLLO_ROBODOJO_DATASET`,
`ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT`, `ALPHAAPOLLO_ROBOTICS_RUN_DIR` and the
launcher/checkpoint variables of `robodojo_pi05_direct.yaml`. Diana sets
`ALPHAAPOLLO_SERVED_AGENT_DIR` and `ALPHAAPOLLO_SERVED_MODEL_LABEL` itself.

Model endpoints:

| Model | `OPENAI_BASE_URL` | `OPENAI_MODEL_NAME` |
|---|---|---|
| Qwen on A800/A100 | `http://127.0.0.1:19400/v1` (model-gateway) | `qwen3.8-27b-fp8` |
| Qwen on RTX 3090 hosts | `http://127.0.0.1:14080/v1` (Desktop gateway) | `qwen3.8-27b-fp8` |
| GPT | the OpenAI-compatible endpoint you use | for example `gpt-6-astra` |
| DeepSeek | the DeepSeek OpenAI-compatible endpoint | the DeepSeek chat model |

Keys come from your own credential sources. Never write them into a config.

## Smoke run (one episode per mode)

```bash
alphadiana run configs/robotics/robodojo_general_llm_tools.yaml -o output_dir=./general-smoke
alphadiana run configs/robotics/robodojo_general_pi_coding.yaml -o output_dir=./general-smoke
```

The bundled configs select prepared task index 6 (`build_tower`) as one
case. Fast-subset campaigns replace `config_paths` and the benchmark
selection with the frozen `fast10` cases from #332.
