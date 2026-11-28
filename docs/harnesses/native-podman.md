# Pi and DeepSeek Harness execution

Select `agent.name: pi` or `deepseek_harness`. These are generic text/file agents,
not Harbor/TB2 adapters. By default, each solve gets a disposable rootless Podman container,
workspace, home and session. Do not configure a second sandbox. Podman is the
default runtime. Host execution requires the explicit process configuration below.

## Build and select the immutable runtime

From the Diana checkout:

```bash
podman build -t localhost/diana-native:1 \
  -f alphadiana/harness/_native/deploy/Containerfile \
  alphadiana/harness/_native/deploy
podman image inspect localhost/diana-native:1 --format '{{.Id}}'
```

Set `HARNESS_IMAGE` to that image's full `sha256:<64 hex>` identity, not its tag.
Alternatively supply a locally installed `repository@sha256:<digest>`. Execution
never pulls an image. The image locks Pi 1.5.0, DeepSeek SDK/runtime 0.1.2rc1,
Node base digest, npm dependencies and Python wheels/hashes. Debian system
packages are resolved at build time; this is not a bit-identical rebuild promise.
Archive the built image for replay; its content identity covers those packages.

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

Shared fields are image, model, api_base, api_key, system_prompt, timeout,
max_tokens, max_turns, reasoning, runtime (`podman` or `process`), training,
and the candidate fields below. Process mode adds the local paths documented below. `_execution_id` is reserved for the evaluator. Unsupported
model reasoning settings fail in the native harness. DeepSeek uses its official
`sdk-minimal` profile and `deepseek-official` adapter; an endpoint must implement
that adapter's compatible chat protocol. Pi uses an explicit OpenAI-compatible
provider. Pi also accepts `context_window`, `presence_penalty`, `sampling_params`, `bash_timeout`,
`model_compat`, `thinking_level_map`, and `thinking_budget`;
DeepSeek rejects these Pi-only settings.

Pi also accepts an optional [task-granted MCP tool session](pi-mcp-tools.md)
for evaluation. It requires explicit public task grants. Candidate extensions
are disabled by default; only the explicitly admitted
[public-tool composition](pi-mcp-tools.md#bind-the-service-and-task-grants) is supported.
Enabled native training capture remains incompatible.

- Set `context_window` below the provider's model limit to account for tokenizer
  differences. For ordinary evaluation, a window above
  `max(max_tokens, 16384) + 4096` provides recommended compaction headroom; the
  validator requires only a positive integer. Pi keeps its native 16,384-token
  compaction reserve even when the solver has a larger output budget; recent
  context retention shrinks for smaller windows. Ordinary windows at or below
  that reserve can trigger compaction as soon as context is present. Enabled
  training disables automatic compaction to preserve the captured trajectory
  and model-call budget. This does not increase the configured context or token
  limits; training tasks must still fit the serving model's context limit.
- `presence_penalty` is an optional finite number from -2 to 2, forwarded to each
  OpenAI-compatible request. Omit it to keep the provider default. Do not combine
  it with enabled `training`, whose capture policy owns the sampling parameters.
- `sampling_params` is an optional Pi object forwarded as the official SDK
  `samplingParams`. It may set `temperature` from 0 to 2, `top_p` from 0 to 1,
  and integer `top_k` from 1 to 1000. Omit it to keep the provider default.
  It cannot carry any other request field, and enabled `training` rejects it.
- `bash_timeout` is an optional positive integer in seconds, below the overall
  `timeout`, supported in Pi Podman images with GNU timeout and Bash. Each shell
  call gets this budget; a timed-out shell returns exit 124 to Pi, allowing the
  model to continue. GNU timeout sends TERM to the shell group, then KILL after
  five seconds if needed. The overall task deadline still applies.
- `max_turns` is an optional positive integer; Hebe's bounded Pi presets use 20.
  In Pi evaluation/Meta-Harness episodes, each model request receives one transient
  reminder with remaining assistant turns (including the next response) and
  remaining task seconds. Time includes runtime startup, generation and tools;
  it is a snapshot, not a new per-request allowance. The last-turn reminder asks
  for the required final deliverable without further tools. Reminders do not
  accumulate in the session or create assistant turns. Keep the same budget
  policy for baseline and candidates.
  The last permitted tool-use or length-truncated turn keeps its response and
  completed tool results and reports `finish_reason=length`. The cap also applies
  when Pi would retry a generation after overflow compaction. A normal final
  answer on the last turn still completes normally. A turn
  limit cannot interrupt a long generation or tool call; any configured task deadline
  still applies. Enabled native training retains its existing hard cutoff but receives
  no transient reminders, preserving exact-prefix/token-capture validation.
  `training.enabled: false` uses the evaluation behavior. DeepSeek retains its
  existing step limit; these dynamic reminders are Pi-specific.
  Podman users must rebuild/select an immutable image containing the updated
  bridge; updating the host checkout or Hebe pin does not patch an existing image.

### Pi thinking controls

Pi 1.5.0 reads provider compatibility and effort mappings from `models.json`,
and numeric reasoning budgets from `settings.json`. The bridge forwards
`model_compat` as the model's `compat`, `thinking_level_map` as
`thinkingLevelMap`, and `thinking_budget` into the requested level's
`thinkingBudgets` entry. Pi reads xhigh's numeric budget from the **high** key;
the effort sent to the provider remains xhigh. Existing settings and other
levels' budgets are retained, except that enabled training sets
`compaction.enabled` to `false` even when inherited settings enable it. Other
compaction fields remain intact. Omitted `training.enabled` means enabled;
ordinary evaluation and explicitly disabled training retain their existing
compaction behavior.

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

These values illustrate independent controls, not recommended experiment
budgets. The mapping must match the provider. In particular, Pi's legacy
`qwen-chat-template` format toggles thinking but does not propagate the selected
effort; the explicit `chat-template` mapping above does. A null level disables
it, while an explicit xhigh mapping prevents Pi from clamping it to high.

The budget must be a positive integer below `max_tokens`, with an enabled
`reasoning` level and an explicit `thinkingTokenBudgetField`. It limits thinking
per model request, not total tokens across an episode. Pi can further reduce
output and thinking budgets to fit the remaining context. Provider-side budget
enforcement must be configured separately; Diana forwarding the field does not
prove a particular server implements it. When `thinking_budget` is configured,
Diana checks the selected Pi executable before generation and requires a stable
version of at least 0.85.1. Older, unrecognized, or unverifiable versions fail
with the actual executable/version and an upgrade-or-omit instruction; the
incompatible runtime is rejected before it can silently drop the budget. The
bounded version check consumes the same task timeout. Runs without
`thinking_budget` keep their existing startup path. With `reasoning: off`, omit
`thinking_budget`; `omitWhenOff` removes effort from the template kwargs.

Thinking controls and `max_turns` can be used together. The transient runtime
reminder does not replace the configured thinking budget, completion ceiling or
hard turn cutoff. Verify the provider request and rebuilt image when combining
these controls; separate configuration tests do not establish deployment parity.

In a fresh runtime the bridge also sets Pi's HTTP idle timeout from the task
`timeout`, retaining any explicit existing Pi setting. This avoids an unrelated
five-minute idle cutoff while a provider buffers tool arguments. With a finite
timeout, the owner task deadline and subprocess timeout remain in force; this
grants no extra turns or tokens.

For an explicitly unbounded Pi evaluation diagnostic, set `timeout: null`.
This removes the harness subprocess deadline and defaults Pi's HTTP idle setting
to its supported disabled value, `0`; explicit existing Pi settings still win.
Pi 1.5.0 implements this convention with its own transport ceiling of about
24.9 days; Diana does not substitute a large numeric task timeout.
The runtime reminder reports `Remaining task time: unlimited (no task-time limit)`
unless an enclosing owner supplies a finite deadline. That finite deadline remains
authoritative. Remove enclosing worker/run time caps separately when the whole
diagnostic must be unbounded. The assistant-turn limit, thinking and completion
budgets, official judging, and bounded resource cleanup are unchanged. This mode
is not supported by DeepSeek or enabled native training. Record it as a distinct
diagnostic rather than an equal-time comparison with timed runs.

Both process and Podman runtimes use this configuration path. For Podman, rebuild
and explicitly select an immutable image containing the updated bridge; changing
the host package does not update an existing image. No model, GPU, or endpoint
is selected by these settings.

No host credentials/configuration are discovered by the solvers.

## Explicit host process execution

For trusted tasks on Linux or a qualified native macOS host, install `alphadiana[native-process]`, select
`runtime: process`, and use an installed executable.
Pi uses `pi_bin`; DeepSeek uses `dsh_python`, the Python interpreter containing
its SDK. Use absolute executable paths and an existing, owned `process_root`
directory with mode `0700`. Do not combine these settings with `image`.

DeepSeek on native macOS additionally requires explicit `shell_mode: subprocess`.
The pinned SDK's default persistent PTY shell invokes the setuid `/bin/ps`, which
cannot execute under the required Seatbelt ownership label. Setup rejects that
incompatible persistent mode before launching a model. The subprocess mode uses
the same SDK and its official `dsh-bash-local`, `dsh-shell-env`, and `dsh-tool-bash`
plugins, selected through an SDK profile patch. Each Bash call starts a fresh
shell; working directory and exported variables do not persist between calls.
File changes still persist within the task workspace. The tool schema and prompt
describe this behavior, background tool mode is disabled, and command deadlines
cannot exceed the task timeout. This mode never weakens process ownership or
replaces `/bin/ps`. Pi rejects this DeepSeek-only setting.

DeepSeek records effective `shell_mode` and `shell_profile` in result metadata.
The subprocess profile identity is `sdk-minimal/subprocess-v1`. Existing
non-Mac deployments retain the default `persistent` profile unless they explicitly
select the subprocess profile. Changing modes changes the experiment protocol;
do not resume a previous persistent-shell run with new semantics. See the
native Mac qualification record (retained in the development evidence archive).

DeepSeek also accepts `request_retries` (a nonnegative integer) and
`stream_idle_timeout` (positive seconds, at most the task timeout). These reach
the SDK provider's normal retry policy and stream-idle watchdog. Retries are
additional attempts within one model step, separate from Diana task retries;
`request_retries: 0` disables that automatic retry policy. The idle limit is not
an absolute whole-request deadline; the existing task timeout remains the outer
bound. Omitting either setting preserves the pinned SDK default (five retries
and the `sdk-minimal` profile's 48-hour idle setting, still bounded by the task
deadline). Metadata records explicitly selected limits, or `sdk-default` when
omitted; native events retain actual retries and their failure codes.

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
metadata records `process` and `host_process_workspace`. Host processes run with
the user's permissions; use this mode for trusted code. Podman provides container
isolation when required. Model settings and native token capture use the same
contracts in both modes.

Controllers that terminate an evaluator abruptly can reclaim its recorded process
groups with `cleanup_process_execution(execution_id, process_root)` from
`alphadiana.harness.native`. Pass the evaluator's `_execution_id` and configured
root. Cleanup checks recorded leader identities and uses the inherited execution
marker to reclaim detached tools, including Pi shells. Portable leases include
the process creation time to reject reused PIDs; older Linux start-tick leases
remain readable on Linux. Normal completion uses a distinct invocation marker
so another solve in the same execution stays running. Other executions are left
running. Markers do not constrain hostile code running with the user's privileges:
this runtime is not a protected-gold or holdout filesystem boundary.

On macOS, setup probes the available Seatbelt ownership APIs and a protected
`/bin/sleep` child before any target/model work. Each invocation receives a unique
kernel container label before its target starts. The label is inherited across
fork, exec and detached sessions, including protected system executables with
unreadable environments. The allow-default profile establishes **ownership only**;
it does not protect evaluator files or restrict the target's ordinary host access.
Do not treat `host_process_workspace` as a protected-data sandbox.

A durable private invocation lease is published before spawning the wrapper.
Launch and cleanup synchronize on that lease: a cancelled late wrapper cannot
start target code after cleanup. Normal completion settles only that invocation;
`cleanup_execution` settles all recorded invocations after an evaluator is killed,
even if both the target leader and its intermediate parents already exited.
Cleanup checks same-user PID creation identities and exact kernel labels, freezes
owned processes before terminating them, and verifies no live labelled processes
remain. Unknown new ownership or failed cleanup raises and retains the lease for
reconciliation. Unreadable **pre-existing** application identities are recorded
before launch and excluded only while their PID and creation time still match.

The macOS path uses private Seatbelt APIs also declared by Apple WebKit. Missing
APIs, failed inheritance, or a nested/restricted sandbox refuse native target
execution; they never silently fall back to process-tree polling. OS upgrades need
renewed native qualification. Developer-tool shims such as `/usr/bin/python3` or
`/usr/bin/clang` may invoke `xcrun`, which refuses execution inside an App Sandbox
label even with an allow-default profile. Select the actual installed interpreter
or compiler executable (and put its directory on the inherited `PATH`) instead.
Installed Node/Pi and the actual DeepSeek SDK Python remain explicit prerequisites.
Privileged helpers, launchd/service-mediated detached work, and hostile code that
tries to escape its owning runtime are outside this trusted host profile.

See native Mac qualification (retained in the development evidence archive)
for the tested source, process failure cases, runtime checks and limitations.

## Candidate modules

Supply `candidate_root`, `candidate_entry` (relative .ts/.js/.mjs module), and
`candidate_digest` together. Compute the digest using
`alphadiana.harness._native.invocation.tree_digest(Path(root))`.
Pi expects an extension's default export. DeepSeek expects a Cordis plugin's
`apply` export, loaded by an explicit local-module patch. Candidate code may use
relative sibling modules and runtime-installed dependencies; install any extra
fixed dependencies when building a new image, never during evaluation.
Symlinks and special files are rejected. The complete candidate is read-only
mounted in Podman mode. Process mode resolves the candidate path from the caller's
working directory before launching in the task workspace, and loads it with host
permissions. Candidate identity is checked before execution.

The driver passes problem and public attachments only. Attachments are copied
under the task workspace: `/work/attachments` in Podman, or `work/attachments` in
the temporary process directory. Ground truth and task metadata are never serialized.
No host checkout, evaluator output directory or container socket is mounted.
Native model networking reads the connected Podman server version before
creating the task workspace or container: positive majors below 6 retain
`slirp4netns:allow_host_loopback=true`, and major 6 uses isolated `pasta`.
Unreadable, failed, zero or future-major version detection refuses before
dispatch. The client version does not override the remote server version. The query is
bounded by the remaining task deadline; expiration refuses before workspace or
container creation.
Local model services can use `host.containers.internal`; response runtime
metadata records the actual selected `podman_network`. Explicit measurement
transport policies remain unchanged, with `pasta` additionally available via
`MeasurementConfig(transport_network="pasta", ...)`.
This is container filesystem/process isolation, not
a network egress filter. A malicious plugin can access its container's model
credential; use evaluation-scoped credentials.

Responses map final root assistant text, trajectory, finish reason and available
usage to AgentResponse. Missing usage is marked unavailable. Harness failures
raise a sanitized NativeHarnessError so Runner records an error rather than a
valid scored zero, except for the explicitly supported task deadline described
below. Cleanup failures also raise.
Pi role/content parsing is adapted from PR #78 at
198d4db0638a69e57a6de16cf2898ab3420cbe2a without Harbor reward logic.

For training-capable SFT or GRPO episodes, add the `training` block described in
[Pi native-token capture](pi-training.md). The host-side proxy captures native
prompt/output IDs and (for GRPO) behavior log probabilities from the configured
serving endpoint. It sends Pi only a normal chat-completion projection; no
answer re-tokenization is used. Every sample receives a fresh capture endpoint,
and any missing ID, policy attestation, usage mismatch, context reset or
incomplete termination enters the native error path.

### Delivery retries and model-call budget

An exact retry of the latest provider request replays its recorded response.
It retains the same native tokens and uses no additional model call. Changed
requests pass through normal transition validation. Failed captures and older
conversation states cannot replay.

Set `training.finalize_at_budget: true` to request a final answer on the last
permitted model call. The option defaults to `false`. When tools are present,
that last request uses `tool_choice: none`; messages and tool declarations stay
intact. A backend returning tool calls at that point fails validation. Record
this execution policy consistently for baseline and candidate runs.

## Self-validation

```bash
python -m pytest -c pyproject.toml tests -q -rs
ALPHADIANA_NATIVE_IMAGE="$HARNESS_IMAGE" \
ALPHADIANA_LIFECYCLE_IMAGE="$HARNESS_IMAGE" \
  python -m pytest tests/unit/harness/test_native_runtime.py \
    tests/unit/harness/environments/test_native_cleanup_runtime.py -q
```

To exercise an installed Pi executable in process mode:

```bash
ALPHADIANA_PI_BIN=/absolute/path/to/pi \
  python -m pytest tests/unit/harness/test_native_process.py \
    tests/unit/harness/test_pi_context_window.py tests/unit/harness/test_pi_bash_timeout.py \
    tests/unit/harness/test_pi_turn_budget.py -q
```

Put the executable's Node runtime on `PATH`. These process tests run the actual
CLI with a deterministic local model endpoint.

The runtime tests use actual Pi/DeepSeek tools and a deterministic HTTP model
fixture. They cover plugin loading, context compaction, sampling parameters,
shell timeout recovery, training capture and cleanup. Model quality requires
a live-model evaluation. Without the image variables the container checks skip.

### Authenticated endpoints

The pinned Pi version resolves model API key environment references with a `$`
prefix. The bridge uses `$DIANA_MODEL_API_KEY`, populated from private container
stdin; a bare environment variable name would be sent as a literal credential.
The deterministic runtime fixture verifies the Authorization header, including a
non-default test credential. Native containers disable Podman's implicit host
HTTP proxy forwarding; deployment does not inherit a localhost proxy by accident.

### Task deadlines and public inputs

An evaluator-enforced task execution deadline returns `answer=None`,
`finish_reason=timeout`, and `native_harness_timeout_scored_zero=true`. Like the
existing harness policy, this is a completed, valid scored-zero sample. Only the
remaining task budget passed to Podman start/attach (or budget exhaustion after
successful container creation) has this treatment. Container creation/cleanup
failures and provider/request failures remain evaluation errors. An outer Hebe
worker deadline remains an infrastructure failure, not a completed task.

Nested public attachment directories are explicitly staged as 0755 and files as
0644, even under host umask 077, then mounted read-only. This permission change is
limited to disposable public input; source workspaces and evaluator evidence are
not made public. Pi extension callback errors invalidate the result even when
Pi exits successfully and produces an answer. Extracted thinking uses the
normalizer's explicit reasoning type and survives result/trace persistence.


Completed native messages are projected onto Diana's persisted trajectory schema,
including tool call IDs, inputs, tool results, error flags and dedicated reasoning. Original Pi and
DeepSeek events remain in `response_json.native_events` for diagnosis. DeepSeek
usage sums completed assistant-message records; streaming usage chunks describe
the same requests and are not added again. Unreported usage remains unavailable.

An answer ending at the model token limit (`finish_reason=length`) is scored by
the configured scorer, like DirectLLM; an empty truncated answer is scored zero.
This is distinct from a provider/protocol failure and from the wall-clock task
budget, which returns a completed timeout with score zero.

### Endpoint-specific DeepSeek thinking control

DeepSeek's SDK `reasoning: off` serializes `thinking: {type: disabled}`.
That provider-specific field does not establish that an OpenAI-compatible Qwen
endpoint disabled thinking. The optional DeepSeek-only boolean
`enable_thinking` contributes exactly
`chat_template_kwargs: {enable_thinking: <boolean>}` through the pinned SDK's
public `deepseekLlmApiExtensions` registry. No arbitrary request-extension map is
accepted. Conflicting explicit `reasoning` and `enable_thinking` settings fail
before runtime effects. If `enable_thinking: false` is explicit and `reasoning`
is omitted, the SDK reasoning policy defaults to `off` so both wire fields agree.
Pi rejects this field. Omission preserves the previous
endpoint behavior; declare both `reasoning: off` and `enable_thinking: false`
for the Qwen no-thinking profile.

The generated `diana-thinking-v1` plugin runs alongside the official provider
and any candidate plugin; SDK ownership checks reject duplicate registration.
Response metadata records the endpoint toggle and `chat-template-kwargs-v1`
extension identity separately from the native SDK reasoning policy. Actual
pinned-SDK transport tests verify both boolean values, the exact serialized
field and unchanged output cap. Effective model behavior must still be verified
from the endpoint response; a request field alone is not backend attestation.

## Protected native generation on macOS

`disable_tools: true` uses Pi's native
`--no-tools` switch or disables DeepSeek's stock tool plugins and installs an
official monotonic registry guard. Forced read, bash and delegation calls return
native tool errors. MCP extensions are excluded. A candidate plugin can use this
setting only with a validated `macos_sandbox`, which also constrains startup
code and its descendants.

Pi filters candidate-registered tools from the model request. DeepSeek can
advertise a candidate-registered schema, and the registry guard denies any
attempt to execute it. An experiment requiring schema-free generation must
reject such requests at its model gateway before forwarding them.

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

The experiment owner must supply every required Python/Node/SDK installation
and the installed bridge directory as canonical existing directories. Roots are
trusted software grants; never include datasets, evaluator assets, credentials,
or a parent containing them. The actual policy is applied before executing the
bridge or loading candidate code. It allows reads only from those roots, the
candidate snapshot, public task workspace and named system runtime directories;
writes only inside the invocation's `home` and `work`; and outgoing TCP only to
the configured loopback model port. It denies Mach IPC, hardlink/clone creation,
and other filesystem/network operations by default. Forked/exec'd children inherit
both this policy and the existing kernel ownership label. All matching descendants
are reclaimed by the outside owner on success, failure or timeout.

This mode reports `isolation_mode=macos_seatbelt_allowlist_v1`; ordinary process
mode keeps `host_process_workspace`. Protected leases use the strict v2 schema;
legacy v1 cleanup remains supported. The configuration, including read roots,
participates in the existing execution identity and must remain immutable during
optimization. The endpoint must be explicit HTTP `127.0.0.1:PORT`; the kernel
loopback rule covers that port on localhost. The trusted endpoint itself must not
offer host-file access or proxy arbitrary destinations. Training-capture proxies
and external MCP services are unsupported in this profile and fail preflight.

This is a filesystem/network boundary on the qualified Mac, not a CPU/memory
quota or protection against kernel exploits. Software admitted by the owner can
read all bytes inside its read roots. Defaults and Podman execution are unchanged.
See qualification evidence (retained in the development evidence archive) for
actual malicious plugin and child-process checks and their experimental limits.

## Ownership protocol

`macos_process.py` uses a unique Seatbelt container label as the invocation
identity. Its allow-default profile deliberately retains trusted host access.
This is **not** a filesystem or protected-evaluation sandbox. The label can be
queried for protected Apple executables whose environment is hidden, and survives
fork, exec, detached sessions and parent death. A new profile cannot replace the
label on the qualified host.

A mode-0600 invocation lease is fsynced before spawn. The standalone wrapper and
external cleanup lock that lease. The wrapper applies and verifies its label
before executing any target code. Cleanup that wins the lock removes the lease,
preventing a late wrapper from launching. Cleanup that follows launch enumerates
same-user processes by exact kernel label and creation identity, freezes the
family, terminates it and checks that no live member remains. It never infers
ownership from PID alone, a shared process group, or a polled parent chain.

Existing unrelated application sandboxes can deny label queries. Their exact
PID/creation identities are captured before dispatch and excluded only while
unchanged. A new unreadable process is an error, not an unowned assumption. Failed
cleanup retains the lease for reconciliation. The public
`native_harness.cleanup_process_execution(execution_id, process_root)` continues
to reclaim invocations after an evaluator is forcibly terminated. Normal cleanup
preserves a different invocation in the same execution.

The platform-specific lease schema is `alphadiana.native-macos-lease.v1`. Linux
creation-time and historical start-tick lease contracts are unchanged. Results
record `process_ownership: macos-seatbelt-label-v1` alongside `runtime: process`.

## Platform prerequisites

Setup runs a bounded ownership capability probe without model or target calls.
Missing APIs, failure to label the wrapper, failure of protected-child inheritance,
and nested/restricted sandboxes refuse execution. Runtime ownership setup is
charged against the invocation deadline; cleanup has its separate bounded grace.

The implementation uses the Seatbelt SPI declarations present in
[Apple WebKit's SandboxSPI.h](https://github.com/WebKit/WebKit/blob/main/Source/WTF/wtf/spi/darwin/SandboxSPI.h)
and the compiled profile layout used in
[Chromium's Seatbelt implementation](https://chromium.googlesource.com/chromium/src/+/refs/tags/122.0.6261.148/sandbox/mac/seatbelt.cc).
These are private APIs: availability is probed, and OS updates require renewed
qualification rather than a silent fallback.

Use actual installed Node/Python/compiler executables. Apple developer-tool shims
such as `/usr/bin/python3` invoke `xcrun`, which rejects an App Sandbox label even
when its profile allows ordinary host access. Resolve the actual developer tool
outside the invocation and place its directory on the inherited `PATH`. Privileged
helpers, launchd/service-mediated work and hostile ownership escape are outside
this trusted profile. No claim is made for a container-like isolation boundary.
