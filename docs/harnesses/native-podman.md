# Pi and DeepSeek Harness execution

Select `agent.name: pi` or `deepseek_harness`. These are generic text/file agents,
not Harbor/TB2 adapters. By default each solve gets a disposable rootless Podman
container, workspace, home and session; do not configure a second sandbox. Host
execution requires the explicit [process configuration](#explicit-host-process-execution).
No host credentials or configuration are discovered by the solvers.

## Full Pi harness candidates

A Pi candidate may select a JSON manifest as `candidate_entry` instead of a
single JS/TS extension. The existing `candidate_root` and `candidate_digest`
bind the complete read-only bundle. The public
`alphadiana.harness.native.validate_pi_harness_bundle` operation validates it
without loading candidate code.

```json
{
  "schema": "diana.pi-harness-bundle.v1",
  "extension": "extension.ts",
  "system_prompt": "system.md",
  "system_prompt_mode": "append",
  "pi_overrides": {
    "@earendil-works/pi-agent-core/dist/agent-loop.js": "pi/agent-loop.mjs"
  }
}
```

The extension may use the pinned SDK's context, tool, feedback and control hooks
and import candidate-local helper files. The prompt may append to or replace the
fixed initial prompt. Optional `pi_overrides` replace existing `dist` JavaScript
modules in `pi-coding-agent`, `pi-agent-core` or `pi-ai` for this child only. A Node
loader retains original module URLs and relative imports; installed files are
never rewritten. A manifest cannot set model, dataset, transport or budget fields.
External accounting, protected evaluation and the selected Pi version stay fixed.

This needs an image rebuilt with the matching `bridge.py` and `pi_bundle.py`.
Existing single-extension candidates keep their existing runtime path. Changes
in edit scope belong to a new recorded experiment identity, not an in-place
rewrite of a running candidate.

Contents:

- [Build and select the immutable runtime](#build-and-select-the-immutable-runtime)
- [Configuration](#configuration): shared and Pi-only fields, turn budget,
  [thinking controls](#pi-thinking-controls), timeouts, DeepSeek-only settings
- [Candidate modules](#candidate-modules) and [Podman isolation](#podman-isolation-and-networking)
- [Results, deadlines and failures](#results-deadlines-and-failures)
- [Training capture](#training-capture)
- [Explicit host process execution](#explicit-host-process-execution), including
  [macOS ownership](#macos-ownership-protocol) and
  [protected generation](#protected-native-generation-on-macos)
- [Self-validation](#self-validation)

> **Image updates.** Configuration is interpreted by the bridge inside the image.
> After updating the Diana checkout or a consumer's dependency pin, rebuild and
> explicitly select a new immutable image; an existing image is never patched.

## Build and select the immutable runtime

From the Diana checkout:

```bash
podman build -t localhost/diana-native:1 \
  -f alphadiana/harness/_native/deploy/Containerfile \
  alphadiana/harness/_native/deploy
podman image inspect localhost/diana-native:1 --format '{{.Id}}'
```

Set `HARNESS_IMAGE` to that image's full `sha256:<64 hex>` identity, not its tag,
or supply a locally installed `repository@sha256:<digest>`. Execution never pulls
an image.

The image locks Pi 1.5.0, DeepSeek SDK/runtime 0.1.2rc1, the Node base digest,
npm dependencies and Python wheels/hashes. Debian system packages are resolved at
build time, so this is not a bit-identical rebuild promise. Archive the built
image for replay; its content identity covers those packages.

```yaml
agent:
  name: pi
  version: model-deployment-v1
  config:
    image: ${HARNESS_IMAGE}
    model: ${OPENAI_MODEL_NAME}
    api_base: ${OPENAI_BASE_URL}
    api_key: ${OPENAI_API_KEY}
    system_prompt: Solve the task using available tools.
    timeout: 120
    # The endpoint limit is 49152; code-heavy prompts can exceed Pi's estimate
    # by 8192 tokens, so retain additional headroom beyond that observed skew.
    context_window: 40000
benchmark:
  name: custom
  config:
    problems:
      - id: addition
        problem: What is 2 + 3? Return only the number.
        answer: '5'
scorer:
  name: exact_match
```

## Configuration

Both process and Podman runtimes use the same configuration path. No model, GPU
or endpoint is selected by these settings.

| Fields | Applies to | Notes |
| --- | --- | --- |
| `image`, `model`, `api_base`, `api_key`, `system_prompt`, `timeout`, `max_tokens`, `max_turns`, `reasoning`, `runtime` (`podman` or `process`), `training` | Pi and DeepSeek | Unsupported model reasoning settings fail in the native harness. |
| `candidate_root`, `candidate_entry`, `candidate_digest` | Pi and DeepSeek | See [candidate modules](#candidate-modules). |
| `pi_bin` / `dsh_python`, `process_root` | Process mode | See [host process execution](#explicit-host-process-execution). |
| `context_window`, `presence_penalty`, `sampling_params`, `bash_timeout`, `model_compat`, `thinking_level_map`, `thinking_budget` | Pi only | DeepSeek rejects them. |
| `runtime_settings`, `final_response_retries` | Pi only | [Explicit Pi runtime settings](pi-runtime-settings.md). |
| `progress_logging` | Pi only | [Pi live progress](pi-live-progress.md). |
| `tool_session` | Pi only | [Task-granted MCP tools](pi-mcp-tools.md). |
| `shell_mode`, `request_retries`, `stream_idle_timeout`, `enable_thinking` | DeepSeek only | Pi rejects them. |
| `disable_tools` | Pi and DeepSeek | Cannot combine with `tool_session`; with a candidate it requires `macos_sandbox`. See [protected native generation](#protected-native-generation-on-macos). |
| `macos_sandbox` | macOS process mode | See [protected native generation](#protected-native-generation-on-macos). |
| `_execution_id` | Reserved | Set by the evaluator. |

Providers:

- **Pi** uses an explicit OpenAI-compatible provider.
- **DeepSeek** uses its official `sdk-minimal` profile and `deepseek-official`
  adapter; the endpoint must implement that adapter's compatible chat protocol.

Pi also accepts an optional [task-granted MCP tool session](pi-mcp-tools.md) for
evaluation. It requires explicit public task grants. Candidate extensions are
disabled by default; only the explicitly admitted
[public-tool composition](pi-mcp-tools.md#bind-the-service-and-task-grants) is
supported. Enabled native training capture remains incompatible.

### Pi context, sampling and shell settings

- **`context_window`**: set it below the provider's model limit to absorb
  tokenizer differences. The validator requires only a positive integer; for
  ordinary evaluation a window above `max(max_tokens, 16384) + 4096` gives the
  recommended compaction headroom.
  - Pi keeps its native 16,384-token compaction reserve even when the solver has
    a larger output budget; recent-context retention shrinks for smaller windows.
    Ordinary windows at or below that reserve can trigger compaction as soon as
    context is present.
  - Enabled training disables automatic compaction to preserve the captured
    trajectory and model-call budget. It does not raise context or token limits;
    training tasks must still fit the serving model's context limit.
- **`presence_penalty`**: optional finite number from -2 to 2, forwarded to each
  OpenAI-compatible request. Omit it to keep the provider default. Not allowed
  with enabled `training`, whose capture policy owns sampling.
- **`sampling_params`**: optional object forwarded as the official SDK
  `samplingParams`. It may set `temperature` (0–2), `top_p` (0–1) and integer
  `top_k` (1–1000), and no other request field. Omit it to keep the provider
  default. Enabled `training` rejects it.
- **`bash_timeout`**: optional positive integer seconds, below `timeout`;
  requires a Pi Podman image with GNU timeout and Bash. Each shell call gets this
  budget. A timed-out shell returns exit 124 to Pi and the model can continue.
  GNU timeout sends TERM to the shell group, then KILL after five seconds if
  needed. The overall task deadline still applies.

### Turn budget (`max_turns`)

`max_turns` is an optional positive integer (AlphaHebe's bounded Pi presets use
20). Keep the same budget policy for baseline and candidates.

- **Reminders.** In Pi evaluation/Meta-Harness episodes, each model request
  receives one transient reminder with the remaining assistant turns (including
  the next response) and remaining task seconds. Time includes runtime startup,
  generation and tools; it is a snapshot, not a new per-request allowance.
  Reminders do not accumulate in the session or create assistant turns.
- **Last turn.** The last-turn reminder asks for the required final deliverable
  without further tools. A normal final answer on the last turn completes
  normally. The last permitted tool-use or length-truncated turn keeps its
  response and completed tool results and reports `finish_reason=length`. The cap
  also applies when Pi would retry a generation after overflow compaction.
- **Limits.** A turn limit cannot interrupt a long generation or tool call; any
  configured task deadline still applies.
- **Training.** Enabled native training keeps its hard cutoff but receives no
  reminders, preserving exact-prefix/token-capture validation.
  `training.enabled: false` uses the evaluation behavior.
- **DeepSeek** keeps its own step limit; the dynamic reminders are Pi-specific.

### Pi thinking controls

Pi 1.5.0 reads provider compatibility and effort mappings from `models.json`,
and numeric reasoning budgets from `settings.json`. The bridge forwards:

| Diana field | Pi setting |
| --- | --- |
| `model_compat` | the model's `compat` |
| `thinking_level_map` | `thinkingLevelMap` |
| `thinking_budget` | the requested level's `thinkingBudgets` entry |

Pi reads xhigh's numeric budget from the **high** key; the effort sent to the
provider remains xhigh. Existing settings and other levels' budgets are retained.
The exception is enabled training (omitted `training.enabled` means enabled),
which sets `compaction.enabled` to `false` even when inherited settings enable
it; other compaction fields stay intact.

For a provider that accepts effort in chat-template kwargs and a separate
`thinking_token_budget` request field, use this fragment inside Pi's `config`:

```yaml
reasoning: medium
max_tokens: 81920
context_window: 131072
thinking_budget: 32768
model_compat:
  supportsDeveloperRole: false
  supportsReasoningEffort: false
  thinkingFormat: chat-template
  chatTemplateKwargs:
    enable_thinking: {"$var": thinking.enabled}
    preserve_thinking: true
    reasoning_effort: {"$var": thinking.effort, omitWhenOff: true}
  thinkingTokenBudgetField: thinking_token_budget
thinking_level_map:
  minimal: null
  high: null
  xhigh: xhigh
  max: null
```

These values illustrate independent controls, not recommended budgets. The
mapping must match the provider. Pi's legacy `qwen-chat-template` format toggles
thinking but does not propagate the selected effort; the explicit
`chat-template` mapping above does. A null level disables that level, while an
explicit xhigh mapping prevents Pi from clamping it to high.

`thinking_budget` rules:

- Must be a positive integer below `max_tokens`, with an enabled `reasoning`
  level and an explicit `thinkingTokenBudgetField`. With `reasoning: off`, omit
  it; `omitWhenOff` removes effort from the template kwargs.
- Limits thinking per model request, not total tokens across an episode. Pi can
  further reduce output and thinking budgets to fit the remaining context.
- Provider-side enforcement must be configured separately; forwarding the field
  does not prove a particular server implements it.
- When set, Diana checks the selected Pi executable before generation and requires
  a stable version of at least 0.85.1. Older, unrecognized or unverifiable versions
  fail with the actual executable/version and an upgrade-or-omit instruction, so
  the budget is never silently dropped. The bounded check consumes the same task
  timeout. Runs without `thinking_budget` keep the normal startup path.

Thinking controls and `max_turns` can be combined. The transient reminder does
not replace the thinking budget, completion ceiling or hard turn cutoff. Verify
the provider request and rebuilt image when combining them; separate
configuration tests do not establish deployment parity.

### Timeouts and unbounded diagnostics

In a fresh runtime the bridge sets Pi's HTTP idle timeout from the task `timeout`,
keeping any explicit existing Pi setting. This avoids an unrelated five-minute
idle cutoff while a provider buffers tool arguments. With a finite timeout, the
owner task deadline and subprocess timeout remain in force; no extra turns or
tokens are granted.

For an explicitly unbounded Pi evaluation diagnostic, set `timeout: null`:

- The harness subprocess deadline is removed and Pi's HTTP idle setting defaults
  to its supported disabled value, `0` (explicit existing Pi settings still win).
  Pi 1.5.0 applies its own transport ceiling of about 24.9 days; Diana does not
  substitute a large numeric timeout.
- The reminder reports `Remaining task time: unlimited (no task-time limit)`
  unless an enclosing owner supplies a finite deadline, which stays authoritative.
  Remove enclosing worker/run time caps separately if the whole diagnostic must
  be unbounded.
- The turn limit, thinking and completion budgets, official judging and bounded
  resource cleanup are unchanged.
- Not supported by DeepSeek or enabled native training. Record it as a distinct
  diagnostic, not an equal-time comparison with timed runs.

### Authenticated endpoints

The pinned Pi version resolves model API key environment references with a `$`
prefix. The bridge uses `$DIANA_MODEL_API_KEY`, populated from private container
stdin; a bare environment variable name would be sent as a literal credential.
The deterministic runtime fixture verifies the Authorization header, including a
non-default test credential. Native containers disable Podman's implicit host
HTTP proxy forwarding, so deployment does not inherit a localhost proxy by accident.

### DeepSeek request retries

DeepSeek accepts `request_retries` (non-negative integer) and
`stream_idle_timeout` (positive seconds, at most the task timeout). They feed the
SDK provider's normal retry policy and stream-idle watchdog.

- Retries are extra attempts within one model step, separate from Diana task
  retries; `request_retries: 0` disables automatic retry.
- The idle limit is not a whole-request deadline; the task timeout remains the
  outer bound.
- Omitting either keeps the pinned SDK default (five retries and the
  `sdk-minimal` profile's 48-hour idle setting, still bounded by the task deadline).
- Metadata records the explicit limits, or `sdk-default` when omitted; native
  events retain actual retries and their failure codes.

### DeepSeek endpoint thinking control

DeepSeek's SDK `reasoning: off` serializes `thinking: {type: disabled}`. That
provider-specific field does not prove an OpenAI-compatible Qwen endpoint
disabled thinking. The optional DeepSeek-only boolean `enable_thinking` adds
exactly `chat_template_kwargs: {enable_thinking: <boolean>}` through the pinned
SDK's public `deepseekLlmApiExtensions` registry.

- No arbitrary request-extension map is accepted.
- Conflicting explicit `reasoning` and `enable_thinking` fail before runtime effects.
- If `enable_thinking: false` is explicit and `reasoning` is omitted, the SDK
  reasoning policy defaults to `off` so both wire fields agree. Omitting
  `enable_thinking` keeps the endpoint's default behavior.
- For a Qwen no-thinking profile, declare both `reasoning: off` and
  `enable_thinking: false`.

The generated `diana-thinking-v1` plugin runs alongside the official provider and
any candidate plugin; SDK ownership checks reject duplicate registration. Response
metadata records the endpoint toggle and the `chat-template-kwargs-v1` extension
identity separately from the SDK reasoning policy. Pinned-SDK transport tests
verify both boolean values, the exact serialized field and the unchanged output
cap. Verify effective model behavior from the endpoint response; a request field
alone is not backend attestation.

## Candidate modules

Supply `candidate_root`, `candidate_entry` (relative `.ts`/`.js`/`.mjs` module)
and `candidate_digest` together. Compute the digest with
`alphadiana.harness._native.invocation.tree_digest(Path(root))`.

- Pi expects an extension's default export. DeepSeek expects a Cordis plugin's
  `apply` export, loaded by an explicit local-module patch.
- Candidate code may use relative sibling modules and runtime-installed
  dependencies. Install extra fixed dependencies when building a new image, never
  during evaluation.
- Symlinks and special files are rejected. Candidate identity is checked before
  execution.
- Podman mounts the complete candidate read-only. Process mode resolves the
  candidate path from the caller's working directory before launching in the task
  workspace, and loads it with host permissions.

## Podman isolation and networking

The driver passes the problem and public attachments only. Ground truth and task
metadata are never serialized. No host checkout, evaluator output directory or
container socket is mounted.

- Attachments are copied under the task workspace (`/work/attachments` in Podman,
  `work/attachments` in the process directory). Nested public attachment
  directories are staged as 0755 and files as 0644, even under host umask 077,
  then mounted read-only. Only this disposable public input is made readable;
  source workspaces and evaluator evidence are not.
- Model networking reads the connected Podman **server** version (not the client)
  before creating the task workspace or container. Positive majors below 6 use
  `slirp4netns:allow_host_loopback=true`; major 6 uses isolated `pasta`.
  Unreadable, failed, zero or future-major versions refuse before dispatch. The
  query is bounded by the remaining task deadline; expiry also refuses.
- Local model services can use `host.containers.internal`. Response metadata
  records the selected `podman_network`. Explicit measurement transport policies
  are unchanged, with `pasta` also available via
  `MeasurementConfig(transport_network="pasta", ...)`.
- This is container filesystem/process isolation, not a network egress filter. A
  malicious plugin can read its container's model credential; use
  evaluation-scoped credentials.

## Results, deadlines and failures

Responses map final root assistant text, trajectory, finish reason and available
usage to `AgentResponse`.

- **Trajectory.** Completed native messages are projected onto Diana's persisted
  trajectory schema, including tool call IDs, inputs, tool results, error flags
  and dedicated reasoning. Extracted thinking uses the normalizer's explicit
  reasoning type and survives result/trace persistence. Original Pi and DeepSeek
  events remain in `response_json.native_events` for diagnosis.
- **Usage.** Missing usage is marked unavailable. DeepSeek usage sums completed
  assistant-message records; streaming usage chunks describe the same requests
  and are not added again.
- **Errors.** Harness failures raise a sanitized `NativeHarnessError` so Runner
  records an error rather than a valid scored zero. Cleanup failures also raise.
  Pi extension callback errors invalidate the result even when Pi exits
  successfully with an answer.
- **Task deadline.** An evaluator-enforced task execution deadline returns
  `answer=None`, `finish_reason=timeout` and
  `native_harness_timeout_scored_zero=true`: a completed, valid scored-zero sample.
  Only the remaining task budget passed to Podman start/attach (or budget
  exhaustion after successful container creation) gets this treatment. Container
  creation/cleanup failures and provider/request failures remain evaluation
  errors. An outer AlphaHebe worker deadline remains an infrastructure failure,
  not a completed task.
- **Token limit.** An answer ending at the model token limit
  (`finish_reason=length`) is scored by the configured scorer, like DirectLLM; an
  empty truncated answer scores zero. This differs from both a provider/protocol
  failure and the wall-clock deadline above.

## Training capture

For training-capable SFT or GRPO episodes, add the `training` block described in
[Pi native-token capture](pi-training.md). The host-side proxy captures native
prompt/output IDs and (for GRPO) behavior log probabilities from the configured
serving endpoint, and sends Pi only a normal chat-completion projection; no
answer re-tokenization is used. Every sample receives a fresh capture endpoint.
Any missing ID, policy attestation, usage mismatch, context reset or incomplete
termination enters the native error path.

**Delivery retries.** An exact retry of the latest provider request replays its
recorded response with the same native tokens and no additional model call.
Changed requests pass through normal transition validation. Failed captures and
older conversation states cannot replay.

**Final answer at budget.** `training.finalize_at_budget: true` (default `false`)
requests a final answer on the last permitted model call. When tools are present,
that request uses `tool_choice: none` with messages and tool declarations intact;
a backend returning tool calls at that point fails validation. Use the same policy
for baseline and candidate runs.

## Explicit host process execution

For trusted tasks on Linux or a qualified native macOS host:

1. Install `alphadiana[native-process]`.
2. Set `runtime: process` and an absolute installed executable: `pi_bin` for Pi,
   or `dsh_python` (the Python interpreter containing the SDK) for DeepSeek.
3. Set `process_root` to an existing, owned directory with mode `0700`.
4. Do not set `image`.

```yaml
agent:
  name: pi
  config:
    runtime: process
    pi_bin: /absolute/path/to/pi
    process_root: /absolute/path/to/private/workspaces
    model: your-model
    api_base: http://127.0.0.1:8000/v1
    timeout: 120
```

Each solve creates a fresh work directory and HOME, copies public attachments,
and runs the shared JSON bridge in an owned process group. Success, failure and
timeout all clean up that group, including surviving child processes. Runtime
metadata records `process` and `host_process_workspace`. Model settings and
native token capture use the same contracts as Podman.

Host processes run with the user's permissions: use this mode only for trusted
code, and use Podman when isolation is required. `host_process_workspace` is not
a protected-gold, holdout or protected-data boundary.

### Cleanup after evaluator termination

Controllers that terminate an evaluator abruptly can reclaim its recorded process
groups with `cleanup_process_execution(execution_id, process_root)` from
`alphadiana.harness.native`, passing the evaluator's `_execution_id` and
configured root.

- Cleanup checks recorded leader identities and uses the inherited execution
  marker to reclaim detached tools, including Pi shells.
- Portable leases include process creation time to reject reused PIDs; older Linux
  start-tick leases remain readable on Linux.
- Normal completion uses a distinct invocation marker, so another solve in the
  same execution keeps running. Other executions are left running.
- Markers do not constrain hostile code running with the user's privileges.

### DeepSeek shell mode on macOS

DeepSeek on native macOS requires explicit `shell_mode: subprocess`. The pinned
SDK's default persistent PTY shell invokes the setuid `/bin/ps`, which cannot run
under the required Seatbelt ownership label; setup rejects persistent mode before
launching a model.

- The subprocess mode uses the same SDK and its official `dsh-bash-local`,
  `dsh-shell-env` and `dsh-tool-bash` plugins, selected through an SDK profile patch.
- Each Bash call starts a fresh shell: working directory and exported variables do
  not persist between calls; file changes in the task workspace do. The tool schema
  and prompt describe this, background tool mode is disabled, and command
  deadlines cannot exceed the task timeout.
- It never weakens process ownership or replaces `/bin/ps`.
- Results record effective `shell_mode` and `shell_profile`; the subprocess profile
  identity is `sdk-minimal/subprocess-v1`. Non-Mac deployments keep the default
  `persistent` profile unless they select subprocess explicitly.
- Changing modes changes the experiment protocol; do not resume a persistent-shell
  run with new semantics.

### macOS ownership protocol

`macos_process.py` gives each invocation a unique Seatbelt (kernel container)
label as its identity. The allow-default profile establishes **ownership only**:
it deliberately keeps trusted host access, does not protect evaluator files and is
not a filesystem or protected-evaluation sandbox.

**Setup.** Before any target/model work, setup runs a bounded capability probe:
the Seatbelt ownership APIs and a protected `/bin/sleep` child. Missing APIs,
failure to label the wrapper, failed protected-child inheritance, or a
nested/restricted sandbox refuse native execution; there is never a silent
fallback to process-tree polling. Ownership setup is charged against the
invocation deadline; cleanup has its own bounded grace.

**Label.** The wrapper applies and verifies its label before executing target
code. The label is inherited across fork, exec, detached sessions and parent
death, can be queried even for protected Apple executables with unreadable
environments, and cannot be replaced by a new profile on the qualified host.

**Lease.** A mode-0600 private invocation lease is fsynced before the wrapper is
spawned. The wrapper and external cleanup lock that lease, so cleanup that wins
the lock removes it and a cancelled late wrapper cannot start target code.

**Cleanup.** Cleanup enumerates same-user processes by exact kernel label and
creation identity, freezes the family, terminates it and verifies that no live
labelled process remains. It never infers ownership from a PID alone, a shared
process group or a polled parent chain.

- Normal completion settles only its own invocation; another invocation in the
  same execution keeps running.
- `cleanup_process_execution(execution_id, process_root)` settles all recorded
  invocations after an evaluator is killed, even if the target leader and its
  intermediate parents already exited.
- Unrelated application sandboxes can deny label queries. Their PID/creation
  identities are captured before dispatch and excluded only while unchanged. A
  new unreadable process is an error, not an unowned assumption.
- Failed cleanup or unknown new ownership raises and retains the lease for
  reconciliation.

**Records.** The lease schema is `alphadiana.native-macos-lease.v1`; Linux
creation-time and start-tick lease contracts are unchanged. Results record
`process_ownership: macos-seatbelt-label-v1` alongside `runtime: process`.

**Prerequisites and limits.**

- The implementation uses private Seatbelt SPI declarations from
  [Apple WebKit's SandboxSPI.h](https://github.com/WebKit/WebKit/blob/main/Source/WTF/wtf/spi/darwin/SandboxSPI.h)
  and the compiled profile layout used in
  [Chromium's Seatbelt implementation](https://chromium.googlesource.com/chromium/src/+/refs/tags/122.0.6261.148/sandbox/mac/seatbelt.cc).
  Availability is probed; OS upgrades require renewed native qualification.
- Use actual installed Node/Pi, DeepSeek SDK Python and compiler executables.
  Developer-tool shims such as `/usr/bin/python3` or `/usr/bin/clang` invoke
  `xcrun`, which refuses to run inside an App Sandbox label even with an
  allow-default profile. Resolve the real tool outside the invocation and put its
  directory on the inherited `PATH`.
- Privileged helpers, launchd/service-mediated detached work and hostile code that
  tries to escape its owning runtime are outside this trusted profile. No
  container-like isolation is claimed.

The native Mac qualification record (tested source, process failure cases,
runtime checks and limitations) is retained in the development evidence archive.

## Protected native generation on macOS

`disable_tools: true` uses Pi's native `--no-tools` switch, or disables
DeepSeek's stock tool plugins and installs an official monotonic registry guard.
Forced read, bash and delegation calls return native tool errors, and MCP
extensions are excluded. A candidate plugin can use this setting only with a
validated `macos_sandbox`, which also constrains startup code and its descendants.

Pi filters candidate-registered tools from the model request. DeepSeek can
advertise a candidate-registered schema, but the registry guard denies executing
it. An experiment requiring schema-free generation must reject such requests at
its model gateway.

Editable native source can combine both controls:

```json
{
  "runtime": "process",
  "api_base": "http://127.0.0.1:18952/v1",
  "disable_tools": true,
  "macos_sandbox": {
    "read_roots": ["/absolute/canonical/trusted/runtime-directory"]
  }
}
```

**Read roots.** The experiment owner supplies every required Python/Node/SDK
installation and the installed bridge directory as canonical existing
directories. Roots are trusted software grants: never include datasets, evaluator
assets, credentials, or a parent containing them. Admitted software can read all
bytes inside its read roots.

**Policy.** Applied before executing the bridge or loading candidate code:

- Reads only from the read roots, the candidate snapshot, the public task workspace
  and named system runtime directories.
- Writes only inside the invocation's `home` and `work`.
- Outgoing TCP only to the configured loopback model port. The endpoint must be
  explicit HTTP `127.0.0.1:PORT`, but the kernel rule allows that port on
  `localhost` (any loopback address), which is broader than the validated
  endpoint. That trusted endpoint must not offer host-file access or proxy
  arbitrary destinations.
- Mach IPC, hardlink/clone creation and other filesystem/network operations are
  denied by default.
- Forked/exec'd children inherit both this policy and the kernel ownership label;
  all matching descendants are reclaimed on success, failure or timeout.

**Records and limits.**

- Reports `isolation_mode=macos_seatbelt_allowlist_v1` (ordinary process mode keeps
  `host_process_workspace`). Protected leases use the strict v2 schema; v1 cleanup
  remains supported.
- The configuration, including read roots, is part of the execution identity and
  must stay immutable during optimization.
- Training-capture proxies and external MCP services are unsupported and fail
  preflight.
- This is a filesystem/network boundary on the qualified Mac, not a CPU/memory
  quota or protection against kernel exploits. Defaults and Podman execution are
  unchanged. Malicious-plugin and child-process qualification evidence is retained
  in the development evidence archive.

## Self-validation

```bash
python -m pytest -c pyproject.toml tests -q -rs
ALPHADIANA_NATIVE_IMAGE="$HARNESS_IMAGE" \
ALPHADIANA_LIFECYCLE_IMAGE="$HARNESS_IMAGE" \
  python -m pytest tests/unit/harness/test_native_runtime.py \
    tests/unit/harness/sandboxes/test_native_cleanup_runtime.py -q
```

The runtime tests use actual Pi/DeepSeek tools and a deterministic HTTP model
fixture. They cover plugin loading, context compaction, sampling parameters,
shell timeout recovery, training capture and cleanup. Without the image variables
the container checks skip. Model quality requires a live-model evaluation.

To exercise an installed Pi executable in process mode (put its Node runtime on
`PATH`; the tests run the actual CLI against a deterministic local endpoint):

```bash
ALPHADIANA_PI_BIN=/absolute/path/to/pi \
  python -m pytest tests/unit/harness/test_native_process.py \
    tests/unit/harness/test_pi_context_window.py tests/unit/harness/test_pi_bash_timeout.py \
    tests/unit/harness/test_pi_turn_budget.py -q
```

Bundle execution uses `dist/cli.js` from the same installed Pi 1.5.0 SDK,
even when the image's ordinary Pi command selects a bundled executable.
This is necessary for candidate-local SDK module overrides to affect execution;
no dependency or Pi version is changed. Missing source CLI files fail before
starting a model request. Ordinary single-file entrypoints retain their CLI.


## Solver token-budget notices

Set `agent_config.token_budget_notice: true` and a positive `context_window` in
Diana's Runner configuration. Hebe exposes these as
`target.config.token_budget_notice` and `target.config.context_window` in its
existing Bash recipes. The Runner applies one request policy to Pi and native
engineering agents through their normal API binding; the native agent does not
need its own prompt template change.

The selected OpenAI-compatible chat endpoint must expose `/tokenize` with a
provider-rendered count and `max_model_len`. Each request receives a labelled
pre-notice input count and remaining context. A second count includes the notice
before the final output cap is chosen. Fixed response caps are retained and
never expanded. Tools, sampling and streaming remain under their original
runtime. Tokenizer failures prevent generation; unsupported generation routes
are rejected rather than silently missing the notice.

The policy refreshes after tools and compaction and replaces an existing trailing
Pi budget notice instead of accumulating messages in the dialogue. Explicit
`false` also removes the earlier Pi notice when legacy runtime settings enable
it; omission retains the harness's original behavior. Content-free request
counts, effective caps and canonical request hashes are retained in
`solver-token-budget.jsonl` under the run output. Credentials and full prompts
are not included in this receipt. Existing runs require an explicit recorded
settings transition; a library installation alone does not migrate them.
