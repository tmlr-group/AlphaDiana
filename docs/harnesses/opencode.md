# OpenCode

The generic `opencode` harness runs the OpenCode CLI and parses its JSON event stream. It supports a normal CLI path with `controller_mode: host|docker|podman` and a task-container path selected by `runtime: swebench_container`.

## Pin and prepare agent software

`agent.config.opencode_version` requests the actual CLI package version in both
the SWE-bench task container and the Podman controller. The existing
`agent.version` remains the experiment/deployment label. The task path can
install a missing package; the controller verifies its preinstalled executable
before calling a model. A supplied version mismatch is an execution failure.
Configurations without `opencode_version` retain their existing behavior.

Prepare a reusable controller image explicitly, using a locally available base:

```python
import alphadiana as ad

recipe = ad.agent(
    "opencode", version="study-v1", controller_mode="podman",
    controller_image="localhost/alphadiana-opencode-podman:latest",
    opencode_version="1.3.3",
)
receipt = ad.prepare_agent(recipe, cache_dir="./prepared-agents")
subject = ad.agent(
    "opencode", version="study-v1", controller_mode="podman",
    opencode_version="1.3.3", prepared_runtime=receipt,
)
```

The Core CLI calls the same Diana operation:

```bash
alphadiana prepare-agent configs/examples/opencode_preparation.yaml \
  --cache-dir ./prepared-agents > prepared-opencode.json
```

The returned receipt contains the immutable image, requested/observed package
versions, recipe and implementation digests, platform/user and available package
inventory digest. `preparation_seconds` describes the original preparation;
`reused` identifies a subsequent cache hit. A recipe binds its base image,
installer implementation and command, preparation implementation and runtime
platform/user. The resulting image ID identifies the actual software bytes.

Preparation supplies no task mount, model settings or solver credentials.
Each execution starts its own container and then applies its declared memory
policy. Use either `prepared_runtime` or `controller_image` in an execution
configuration. Runtime identity changes refuse reuse of saved pinned results;
select a new `run_id`. The initial standard installer supports Linux amd64;
other architectures require an explicit suitable custom installer.

The cache uses Core's local file lease and atomic publication. Preserve its lock
files while preparations are active. Copying a receipt to another host also
requires transferring or otherwise making its exact image available there.

## Solve dispatch

`OpenCodeAgent.solve()` has two branches:

- `runtime: swebench_container` requires a live task-bound sandbox and runs OpenCode inside the SWE-bench repository container;
- otherwise the harness builds a task work directory and launches the CLI through the selected controller.

Controller mode is independent of the benchmark sandbox. Podman is preferred for current standard-reasoning paths that have validated readiness configs. Docker remains a legacy/baseline controller, and host mode is primarily for debugging.

## Controller modes

| Mode | Boundary | Notes |
| --- | --- | --- |
| `host` | OpenCode process on the host | Simplest, weakest task-runtime separation |
| `docker` | Ephemeral controller container | Uses the Docker controller image |
| `podman` | Rootless controller container | Uses the Podman-only controller image and records Podman provenance |

The controller receives the task directory, generated OpenCode config, provider environment, and attachments. Container execution is a stronger runtime boundary, not a formal security guarantee.

## Build the Podman controller image

From the repository root:

```bash
podman build \
  -f alphadiana/harness/opencode/deploy/Containerfile.podman-controller \
  -t localhost/alphadiana-opencode-podman:latest \
  alphadiana/harness/opencode/deploy
```

This builds a local image from Ubuntu 22.04 with Node.js 22, OpenCode 1.3.2,
and task tools. The final argument is the build context; `-t` names the image.
Set `controller_image` to that same tag. The image runs OpenCode; inference
uses the configured provider endpoint. Record the installed image identity
and binary version for experiments. See the [Python API example](../getting-started/python-api.md)
for the complete run and export sequence.

## Generated provider config

For the CLI path, the harness writes `xdg-config/opencode/opencode.json` and selects
the bundled `@ai-sdk/openai-compatible` provider. Its SDK initialization options
contain only the resolved base URL, API key and timeout. Completion controls
(`temperature`, `top_p`, `max_tokens`, thinking template arguments and logprobs)
belong to the native model's `options`. OpenCode 1.3.2 ignores those controls when
placed in provider initialization options. The SWE configuration uses the same
request-options owner.

When `context_limit` is set, the model entry also contains:

```json
{
  "limit": {
    "context": 60000,
    "output": 32000
  }
}
```

`output_limit` is used only with `context_limit`; its default in that block is
`max_tokens` when supplied, otherwise `32000`. The model output reservation and
request cap stay separate: an explicit `max_tokens` must not exceed
`output_limit`. OpenCode also uses the model reservation for proactive compaction.

## CLI invocation

The normal command shape is:

```text
opencode run --format json --dir <workdir> --title <task_id>
  [--model custom/<model>] [--agent <agent>]
  [--session <prior_session>] [--print-logs] [--log-level <level>]
  [--file <attachment>]... -- <prompt>
```

`--session` is present only when persistent memory is enabled, a prior session ID exists, and `fresh_session` is false.

The harness sets `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `XDG_CONFIG_HOME`, and `OPENCODE_DISABLE_CHANNEL_DB=1`, then removes inherited proxy variables and `OPENAI_MODEL_NAME`. Disabling channel-specific DB suffixes keeps the persistent session store on a stable filename across controller invocations.

Host execution also owns `XDG_DATA_HOME`, `XDG_CACHE_HOME` and `XDG_STATE_HOME`
inside its task workspace (or explicitly persistent workspace). It removes
ambient `OPENCODE_*` overrides, disables model-catalog fetching, updates,
default plugins, project configuration and external skill discovery. This keeps
the declared provider and task state independent of the user's global session.
System-managed OpenCode policy is still respected.

## Answer, events, and failures

OpenCode JSON events are parsed into assistant text, lifecycle/tool events, reasoning trajectory, and session ID. On abnormal exits the harness can prefer preserved partial model output over a shorter assistant event stream. Ordinary benchmark answers are extracted from the chosen model text; SWE-bench uses a patch extractor.

The important status split is:

- process timeout (`returncode=-1`) returns `answer=None`, `finish_reason: timeout`, and `opencode_timeout_scored_zero=true`; it scores zero and is checkpoint-complete;
- a non-timeout non-zero exit is an agent error;
- a structured provider/tool failure is preserved as the corresponding error;
- lifecycle-only or empty assistant output becomes `agent_empty_output`, not a synthetic answer.

`OpenCodeTimeout` is supporting metadata, not the universal top-level task status.

## Persistent memory

Memory controls are opt-in and implemented in the current generic harness:

| Key | Effect |
| --- | --- |
| `persistent_memory` | Pins one workdir/HOME and enables native session chaining |
| `fresh_session` | Starts a new native session per task while using the harness prompt-memory bank |
| `compact_after_task` | Runs the Docker-only summarize/compact flow after eligible tasks |
| `memory_freeze` | Snapshots the post-build persistent HOME and restores it for independent frozen tasks |
| `oracle_feedback` | Adds a ground-truth reflection turn during build tasks |
| `context_limit`, `output_limit` | Declares a proactive native compaction margin |

With ordinary persistent mode, the harness stores the latest native session ID and supplies it to the next task. With `fresh_session`, it does not chain `--session`; instead, accumulated task summaries are injected into the prompt. Transfer configs use `task.metadata.memory_mode: build|frozen` to decide whether state may advance.

`oracle_feedback` reveals the official answer to a post-solve reflection turn. This changes the experimental condition and must be reported explicitly; it is not a neutral runtime optimization.

## SWE-bench task-container path

`runtime: swebench_container` requires `sandbox.name: swebench_container`. The runtime manager executes OpenCode inside the prepared repository container, preserves stdout/stderr/session artifacts, and returns a git diff or extracted patch. Do not mix controller-mode claims from the generic CLI path into this task-container path.

## Logprobs and attachments

When logprob capture is enabled, the harness places the shared capture proxy in front of the configured provider and records request overrides plus captured records. Streaming can remain enabled because the proxy parses SSE.

Image attachments are copied into the work directory and passed with repeated `--file`. The generated model config declares image input capability for tasks that actually have image attachments.

## Config reference

Common keys include:

| Area | Keys |
| --- | --- |
| Runtime | `runtime`, `controller_mode`, `controller_image`, `controller_network` |
| Provider | `model`, `model_name`, `api_model`, `api_base`, `api_key` |
| Sampling | `temperature`, `top_p`, `max_tokens`, `streaming`, `enable_thinking` |
| CLI | `timeout`, `opencode_bin`, `agent`, `print_logs`, `log_level` |
| Prompt/skills | `system_prompt`, `skill_folder`, `agent_md_path`, `agent_md_content` |
| Memory | `persistent_memory`, `fresh_session`, `compact_after_task`, `memory_freeze`, `oracle_feedback`, `context_limit`, `output_limit` |
| Observability | shared logprob-capture settings |

OpenCode configuration is checked by the public
`alphadiana.harness.opencode.validate_config(config)` contract
(`OPENCODE_CONFIG_API_VERSION = 1`). Experiment validation, agent setup, software
preparation and the SWE task-container manager reuse it. The check does not start
processes, inspect images, read deployment files or call models. Resolve environment
references before calling this Python API; executable/file availability remains a
runtime prerequisite.

Unknown fields, lossy numeric/boolean coercions, conflicting aliases and settings
ignored by the selected mode now raise `ValueError` before runtime setup. Examples:
`image`, `runtime: process`, `presence_penalty`, `logprob_capture` and `max_turns`
are not implemented OpenCode options. Use `controller_image`, `controller_mode`,
and `capture_logprobs` where applicable. A separate higher-level experiment
compiler may translate its own documented runtime/image vocabulary before this
provider boundary; the provider does not guess aliases.

- Generic CLI uses `runtime: ""` (or omitted/null) and `controller_mode:
  host|docker|podman`. `runtime: swebench_container` is the separate task-container
  path and rejects CLI controller, markdown, skill and memory controls.
- `controller_image`, `controller_network` and `skill_folder` require a container
  controller. `opencode_bin` is host-only; container launch uses its fixed binary.
  Permissions and explicit logprob proxy addresses belong to SWE task containers;
  proxy addresses require `capture_logprobs: true` and the advertise-host alias
  must have exactly one authority.
- Explicit `model`, `model_name` and `api_model` must identify the same provider
  model (the first provider prefix in `model` is stripped). `agent_md_path` and
  `agent_md_content` are alternatives. A custom agent name must be a simple name. `log_level` uses the documented
  `DEBUG|INFO|WARN|ERROR` CLI values ([OpenCode CLI](https://opencode.ai/docs/cli/)).
- Agent markdown may specify native prompt, display, permissions and step controls,
  but cannot carry model, sampling or provider request options. In pinned 1.3.2,
  unknown frontmatter keys become agent options and override model options
  ([native agent schema](https://github.com/anomalyco/opencode/blob/v1.3.2/packages/opencode/src/config/config.ts)).
  Put inference controls in the top-level configuration. Setup reads and freezes
  path-backed markdown, rejecting conflicting fields before target execution;
  pure configuration preflight validates inline markdown without reading paths.
  The prompt belongs in the Markdown body; frontmatter `prompt` is overwritten
  by the native loader and is rejected. Frontmatter `name` is also rejected:
  Diana selects the filename-derived or explicit top-level agent name.
  The selected agent must remain enabled with mode `primary` or `all`; native
  `run` otherwise falls back to its default agent. Display fields, tool booleans,
  and permission actions must match the pinned native schema. Use either legacy
  `tools` or `permission`, and either `steps` or `maxSteps`, avoiding native
  precedence that would silently replace a declared setting.
- Token/timeout limits are positive integers; sampling values are finite, booleans
  are actual booleans, and nullable sampling controls retain their documented
  omission behavior. `output_limit` requires `context_limit` and must be smaller,
  including the default output reservation. `max_tokens` cannot exceed an
  explicit `output_limit`. `input_limit` is rejected because the native custom
  provider drops it; use the supported context control. The CLI always streams,
  so `streaming: false` is rejected. Nonempty `variant` is rejected because these
  generated custom models do not define reasoning variants.
- `fresh_session`, `memory_freeze`, `oracle_feedback` and `compact_after_task`
  require persistent memory. Compaction is Docker-only and excludes fresh
  sessions. Freeze requires a container controller and excludes fresh sessions.
  `memory_enabled` controls only the `strict_memory` check; use
  `persistent_memory` for actual session state. The runner still owns memory-scope
  execution and retry policy.
- Version/installer/prepared-image declarations retain the canonical software
  preparation rules. Explicit installers require an exact version for Podman;
  prepared receipts cannot compete with `controller_image`.

Historical recipes with ignored options must remove those fields or select a
supported consumer explicitly. The current API acceptance examples no longer declare the previously ignored
`presence_penalty`, `input_limit` or `streaming: false`; those declarations were
ignored by native execution. Historical
experiment recipes and recorded runs retain their original requested inputs and
revision identities. Such older recipes declaring `presence_penalty` now reject
until explicitly migrated; no historical result is relabeled as enforcing it. This change does
not add a generic tool policy, new sampling implementation or native Mac OpenCode
runtime acceptance. Inspect preserved `opencode.json` and request evidence for
actual execution qualification.

## Example

```yaml
agent:
  name: opencode
  version: "1.3.2"
  config:
    controller_mode: podman
    controller_image: localhost/alphadiana-opencode-podman:latest
    model: custom/${OPENAI_MODEL_NAME}
    model_name: ${OPENAI_MODEL_NAME}
    api_base: ${OPENAI_BASE_URL}
    api_key: ${OPENAI_API_KEY}
    timeout: 1200
    persistent_memory: false
```

Use the checked-in smoke/readiness config for the intended benchmark and controller. Build and runtime commands vary by path; a generic Docker command is not interchangeable with Podman or SWE-bench task-container execution.

## Artifacts to inspect

- `opencode_config.json` / generated `opencode.json`;
- JSON event stream, partial output, stderr, and session trace;
- `returncode`, answer source, controller provenance, and timeout metadata;
- provider request summaries and logprob sidecars when enabled;
- patch and container artifacts for SWE-bench.

## Related pages

- [Harnesses Overview](./)
- [Sandboxes & Isolation](../architecture/sandboxes.md)
- [Observability & Proxies](../architecture/observability.md)

Preparation requires a Core build providing named image commits and explicit
image removal. Older Core builds receive a capability error before preparation.
Failed commits/publication reclaim only the operation's unique image reference;
published receipts retain their image. Generic image/container operations remain
owned by Core.

### Native token accounting

`AgentResponse.token_usage` aggregates the CLI's emitted `step_finish` token
counters across distinct native step parts. Repeated identical part IDs count
once; conflicting counters are marked unavailable. Prompt tokens include native
`input + cache.read + cache.write`. Completion tokens mirror native `output`;
reasoning remains a separate counter and is not added again. Native `total` is
retained only when every observed step reports it. Cache read/write and uncached
prompt counters remain separately inspectable.

The source and scope are recorded in response metadata. Missing counters produce
an empty usage mapping with an unavailable status; malformed or incomplete steps
mark observed totals partial. These counters cover reported native steps, not
unreported work before interrupted requests. They measure token usage, not a
monetary cost estimate. The pinned native consumer's accounting is documented in
[OpenCode 1.3.2 Session.getUsage](https://github.com/anomalyco/opencode/blob/v1.3.2/packages/opencode/src/session/index.ts).

Fenced assistant output is preserved in full as the task answer, including
multiline programs and indentation. The evaluator owns source extraction;
OpenCode does not reduce a fenced program to its closing fence or last integer.
Non-fenced arithmetic output retains the existing answer extraction behavior.
