# OpenCode

The generic `opencode` harness runs the OpenCode CLI and parses its JSON event
stream. It has two paths:

- **Generic CLI** (default): the harness builds a task work directory and launches
  the CLI through `controller_mode: host|docker|podman`.
- **SWE-bench task container** (`runtime: swebench_container`): OpenCode runs
  inside the prepared SWE-bench repository container.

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

Use the checked-in smoke/readiness config for the intended benchmark and
controller. Build and runtime commands vary by path; a generic Docker command is
not interchangeable with Podman or SWE-bench task-container execution. See the
[Python API example](../getting-started/python-api.md) for the complete run and
export sequence.

## Controller modes

Controller mode is independent of the benchmark sandbox.

| Mode | Boundary | Notes |
| --- | --- | --- |
| `host` | OpenCode process on the host | Simplest, weakest task-runtime separation; mainly for debugging |
| `docker` | Ephemeral controller container | Uses the Docker controller image; legacy/baseline controller |
| `podman` | Rootless controller container | Uses the Podman-only controller image and records Podman provenance; preferred for standard-reasoning paths with validated readiness configs |

The controller receives the task directory, generated OpenCode config, provider
environment and attachments. Container execution is a stronger runtime boundary,
not a formal security guarantee.

### Build the Podman controller image

From the repository root:

```bash
podman build \
  -f alphadiana/harness/opencode/deploy/Containerfile.podman-controller \
  -t localhost/alphadiana-opencode-podman:latest \
  alphadiana/harness/opencode/deploy
```

This builds a local image from Ubuntu 22.04 with Node.js 22, OpenCode 1.3.2 and
task tools. Set `controller_image` to the same tag. The image runs OpenCode;
inference uses the configured provider endpoint. Record the installed image
identity and binary version for experiments.

## Pin and prepare agent software

`agent.config.opencode_version` requests the actual CLI package version in both
the SWE-bench task container and the Podman controller; `agent.version` remains
the experiment/deployment label.

- The task path can install a missing package.
- The controller verifies its preinstalled executable before calling a model.
- A version mismatch is an execution failure.
- Without `opencode_version`, no version is enforced.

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

**Receipt.** Contains the immutable image, requested/observed package versions,
recipe and implementation digests, platform/user and available package inventory
digest. `preparation_seconds` describes the original preparation; `reused` marks a
later cache hit. A recipe binds its base image, installer implementation and
command, preparation implementation and runtime platform/user; the resulting image
ID identifies the actual software bytes.

**Rules.**

- Preparation supplies no task mount, model settings or solver credentials. Each
  execution starts its own container and then applies its declared memory policy.
- Use either `prepared_runtime` or `controller_image` in an execution
  configuration, not both.
- Runtime identity changes refuse reuse of saved pinned results; select a new
  `run_id`.
- The standard installer supports Linux amd64; other architectures need an
  explicit suitable custom installer. Explicit installers require an exact version
  for Podman.
- Preparation requires a Core build providing named image commits and explicit
  image removal; older Core builds get a capability error before preparation.
  Failed commits/publication reclaim only the operation's unique image reference;
  published receipts keep their image. Generic image/container operations remain
  owned by Core.
- The cache uses Core's local file lease and atomic publication. Preserve its lock
  files while preparations are active. Copying a receipt to another host also
  requires making its exact image available there.

## Generated provider config

For the CLI path the harness writes `xdg-config/opencode/opencode.json` and selects
the bundled `@ai-sdk/openai-compatible` provider.

- SDK initialization options contain only the resolved base URL, API key and timeout.
- Completion controls (`temperature`, `top_p`, `max_tokens`, thinking template
  arguments and logprobs) belong to the native model's `options`; OpenCode 1.3.2
  ignores them in provider initialization options. The SWE configuration uses the
  same request-options owner.

When `context_limit` is set, the model entry also contains:

```json
{
  "limit": {
    "context": 60000,
    "output": 32000
  }
}
```

`output_limit` is used only with `context_limit`; its default there is `max_tokens`
when supplied, otherwise `32000`. The output reservation and request cap stay
separate: an explicit `max_tokens` must not exceed `output_limit`. OpenCode also
uses the reservation for proactive compaction.

## CLI invocation

```text
opencode run --format json --dir <workdir> --title <task_id>
  [--model custom/<model>] [--agent <agent>]
  [--session <prior_session>] [--print-logs] [--log-level <level>]
  [--file <attachment>]... -- <prompt>
```

`--session` is present only when persistent memory is enabled, a prior session ID
exists, and `fresh_session` is false.

Environment:

- Sets `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `XDG_CONFIG_HOME` and
  `OPENCODE_DISABLE_CHANNEL_DB=1` (keeps the persistent session store on a stable
  filename across controller invocations).
- Removes inherited proxy variables and `OPENAI_MODEL_NAME`.
- Host execution also owns `XDG_DATA_HOME`, `XDG_CACHE_HOME` and `XDG_STATE_HOME`
  inside its task workspace (or explicitly persistent workspace). It removes ambient
  `OPENCODE_*` overrides and disables model-catalog fetching, updates, default
  plugins, project configuration and external skill discovery, so the declared
  provider and task state are independent of the user's global session.
  System-managed OpenCode policy is still respected.

## Answer, events and failures

OpenCode JSON events are parsed into assistant text, lifecycle/tool events,
reasoning trajectory and session ID. On abnormal exits the harness can prefer
preserved partial model output over a shorter assistant event stream.

**Answer extraction.** Ordinary benchmark answers come from the chosen model text;
SWE-bench uses a patch extractor. Fenced assistant output is kept in full as the
task answer, including multiline programs and indentation; the evaluator owns
source extraction. Non-fenced arithmetic output uses the ordinary answer
extraction.

**Status:**

- Process timeout (`returncode=-1`) returns `answer=None`, `finish_reason: timeout`
  and `opencode_timeout_scored_zero=true`; it scores zero and is checkpoint-complete.
- A non-timeout non-zero exit is an agent error.
- A structured provider/tool failure is preserved as the corresponding error.
- Lifecycle-only or empty assistant output becomes `agent_empty_output`, not a
  synthetic answer.

`OpenCodeTimeout` is supporting metadata, not the universal top-level task status.

### Native token accounting

`AgentResponse.token_usage` aggregates the CLI's `step_finish` token counters
across distinct native step parts:

| Counter | Source |
| --- | --- |
| Prompt tokens | native `input + cache.read + cache.write` |
| Completion tokens | native `output`; reasoning is a separate counter and not added again |
| Total | native `total`, kept only when every observed step reports it |
| Cache read/write, uncached prompt | kept separately inspectable |

- Repeated identical part IDs count once; conflicting counters are marked unavailable.
- Missing counters produce an empty usage mapping with an unavailable status;
  malformed or incomplete steps mark observed totals partial.
- The source and scope are recorded in response metadata.
- Counters cover reported native steps, not unreported work before interrupted
  requests, and measure tokens, not monetary cost.

The pinned consumer's accounting is documented in
[OpenCode 1.3.2 Session.getUsage](https://github.com/anomalyco/opencode/blob/v1.3.2/packages/opencode/src/session/index.ts).

## Persistent memory

Memory controls are opt-in:

| Key | Effect |
| --- | --- |
| `persistent_memory` | Pins one workdir/HOME and enables native session chaining |
| `fresh_session` | Starts a new native session per task while using the harness prompt-memory bank |
| `compact_after_task` | Runs the Docker-only summarize/compact flow after eligible tasks |
| `memory_freeze` | Snapshots the post-build persistent HOME and restores it for independent frozen tasks |
| `oracle_feedback` | Adds a ground-truth reflection turn during build tasks |
| `context_limit`, `output_limit` | Declares a proactive native compaction margin |

- Ordinary persistent mode stores the latest native session ID and supplies it to
  the next task.
- With `fresh_session`, `--session` is not chained; accumulated task summaries are
  injected into the prompt instead.
- Transfer configs use `task.metadata.memory_mode: build|frozen` to decide whether
  state may advance.

`oracle_feedback` reveals the official answer to a post-solve reflection turn. It
changes the experimental condition and must be reported explicitly; it is not a
neutral runtime optimization.

## SWE-bench task-container path

`runtime: swebench_container` requires `sandbox.name: swebench_container` and a
live task-bound sandbox. The runtime manager executes OpenCode inside the prepared
repository container, preserves stdout/stderr/session artifacts, and returns a git
diff or extracted patch. Controller-mode claims from the generic CLI path do not
apply to this path.

## Logprobs and attachments

With logprob capture enabled, the harness places the shared capture proxy in front
of the configured provider and records request overrides plus captured records.
Streaming can stay enabled because the proxy parses SSE.

Image attachments are copied into the work directory and passed with repeated
`--file`. The generated model config declares image input only for tasks that
actually have image attachments.

## Config reference

| Area | Keys |
| --- | --- |
| Runtime | `runtime`, `controller_mode`, `controller_image`, `controller_network` |
| Provider | `model`, `model_name`, `api_model`, `api_base`, `api_key` |
| Sampling | `temperature`, `top_p`, `max_tokens`, `streaming`, `enable_thinking` |
| CLI | `timeout`, `opencode_bin`, `agent`, `print_logs`, `log_level` |
| Prompt/skills | `system_prompt`, `skill_folder`, `agent_md_path`, `agent_md_content` |
| Memory | `persistent_memory`, `fresh_session`, `compact_after_task`, `memory_freeze`, `oracle_feedback`, `context_limit`, `output_limit` |
| Software | `opencode_version`, `prepared_runtime` |
| Observability | shared logprob-capture settings |

### Validation

Configuration is checked by the public
`alphadiana.harness.opencode.validate_config(config)` contract
(`OPENCODE_CONFIG_API_VERSION = 1`). Experiment validation, agent setup, software
preparation and the SWE task-container manager reuse it. The check does not start
processes, inspect images, read deployment files or call models. Resolve
environment references before calling it; executable/file availability remains a
runtime prerequisite.

Unknown fields, lossy numeric/boolean coercions, conflicting aliases and settings
ignored by the selected mode raise `ValueError` before runtime setup. For example,
`image`, `runtime: process`, `presence_penalty`, `logprob_capture` and `max_turns`
are not OpenCode options; use `controller_image`, `controller_mode` and
`capture_logprobs` where applicable. A higher-level experiment compiler may
translate its own documented vocabulary before this boundary; the provider does
not guess aliases.

**Mode rules.**

- Generic CLI uses `runtime: ""` (or omitted/null) with
  `controller_mode: host|docker|podman`. `runtime: swebench_container` rejects CLI
  controller, markdown, skill and memory controls.
- `controller_image`, `controller_network` and `skill_folder` require a container
  controller. `opencode_bin` is host-only; container launch uses its fixed binary.
- Permissions and explicit logprob proxy addresses belong to SWE task containers.
  Proxy addresses require `capture_logprobs: true`, and the advertise-host alias
  must have exactly one authority.
- Prepared receipts cannot be combined with `controller_image`; version, installer
  and prepared-image declarations follow the
  [preparation rules](#pin-and-prepare-agent-software).

**Model and agent rules.**

- Explicit `model`, `model_name` and `api_model` must identify the same provider
  model (the first provider prefix in `model` is stripped).
- `agent_md_path` and `agent_md_content` are alternatives. A custom agent name must
  be a simple name. `log_level` uses the `DEBUG|INFO|WARN|ERROR` CLI values
  ([OpenCode CLI](https://opencode.ai/docs/cli/)).

**Agent markdown rules.** Markdown may set native prompt, display, permissions and
step controls, but not model, sampling or provider request options: in pinned
1.3.2, unknown frontmatter keys become agent options and override model options
([native agent schema](https://github.com/anomalyco/opencode/blob/v1.3.2/packages/opencode/src/config/config.ts)).
Put inference controls in the top-level configuration.

- Setup reads and freezes path-backed markdown, rejecting conflicting fields before
  target execution; pure configuration preflight validates inline markdown without
  reading paths.
- The prompt belongs in the Markdown body. Frontmatter `prompt` (overwritten by the
  native loader) and `name` (Diana selects the filename-derived or explicit
  top-level agent name) are rejected.
- The selected agent must stay enabled with mode `primary` or `all`; native `run`
  otherwise falls back to its default agent.
- Display fields, tool booleans and permission actions must match the pinned
  native schema. Use either legacy `tools` or `permission`, and either `steps` or
  `maxSteps`, so native precedence cannot silently replace a declared setting.

**Limit and sampling rules.**

- Token/timeout limits are positive integers; sampling values are finite; booleans
  are actual booleans; nullable sampling controls keep their documented omission
  behavior.
- `output_limit` requires `context_limit` and must be smaller, including the
  default output reservation. `max_tokens` cannot exceed an explicit `output_limit`.
- `input_limit` is rejected because the native custom provider drops it; use the
  context control.
- The CLI always streams, so `streaming: false` is rejected.
- Nonempty `variant` is rejected; the generated custom models define no reasoning
  variants.

**Memory rules.**

- `fresh_session`, `memory_freeze`, `oracle_feedback` and `compact_after_task`
  require persistent memory.
- Compaction is Docker-only and excludes fresh sessions. Freeze requires a
  container controller and excludes fresh sessions.
- `memory_enabled` controls only the `strict_memory` check; use
  `persistent_memory` for actual session state. The runner still owns memory-scope
  execution and retry policy.

**Older recipes.** Recipes that declare options ignored by native execution (for
example `presence_penalty`, `input_limit` or `streaming: false`) are rejected until
those fields are removed or a supported consumer is selected explicitly. PR #406
removed `presence_penalty` and `streaming: false` from the shipped OpenCode
experiment recipes under `configs/experiments/` and their legacy mirrors. This did
not change effective behavior: OpenCode never forwarded `presence_penalty`, and
its CLI always streams. `alphadiana validate` now applies these OpenCode checks
too, not only `alphadiana run`. Recorded runs keep their original requested
inputs and revision identities; no earlier result is relabeled as enforcing such
an option. Validation adds no generic tool policy,
sampling implementation or native Mac OpenCode runtime acceptance; inspect the
preserved `opencode.json` and request evidence to qualify actual execution.

## Artifacts to inspect

- `opencode_config.json` / generated `opencode.json`
- JSON event stream, partial output, stderr and session trace
- `returncode`, answer source, controller provenance and timeout metadata
- Provider request summaries and logprob sidecars when enabled
- Patch and container artifacts for SWE-bench

## Related pages

- [Harnesses Overview](./)
- [Sandboxes & Isolation](../architecture/sandboxes.md)
- [Observability & Proxies](../architecture/observability.md)
