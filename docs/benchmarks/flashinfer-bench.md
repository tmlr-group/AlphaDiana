# FlashInfer-Bench

## Contract and scope

`flashinfer_bench` is both a benchmark and a scorer registry key. Each task is one
official Definition. Direct generates one single-file Python/Triton candidate;
the scorer wraps it in an official Solution and evaluates every workload for that
definition. No repair loop, training, extra sampling or imported optimized
solutions. C++/CUDA/TileLang source packaging is not implemented in this first
Python/Triton baseline; selecting another language fails explicitly.

Two evaluated subjects are admitted. `direct_llm` keeps the pinned Direct
baseline checks and `prompt_profile: direct` (the default prompt, unchanged); it
has no tools, so workloads and the dataset stay private by construction.

The `apollo` subject adapter runs a tool-using agent in the scorer's process on
the host that holds the dataset snapshot (`workloads/`, upstream `solutions/`).
It is therefore admitted only when its recipe confines every agent action to the
task directory, verified from the loaded recipe rather than trusted from
documentation:

- `prompt_profile: agent_file`, `num_samples: 1`, `task_retries: 0`;
- solver-only: no verifiers, `environment.type: none`, one agent step that is
  the workflow output;
- exactly one external **Pi** runtime with `candidate_file: main.py`,
  `tools` drawn only from Apollo's workspace tools (`read`, `bash`, `edit`,
  `write`, `grep`, `find`, `ls`) and a digest-pinned `workspace_tool_image`, so
  those tools run in rootless Podman with only the task directory mounted (no
  other host path, network or GPU), and an installed Apollo that implements it;
- the **effective** Pi tools — runtime `tools` plus the `tools` of every
  workflow role that runs on it, as Apollo grants them — are all workspace
  tools (host-side tools such as `sage_execute` are rejected);
- Pi `tool_mode: no_builtin` (no host built-in tools), `isolate_discovery: true`,
  and only allow-listed runtime and session options: no `session.cli`,
  `session.env`, `mcp_servers` or launcher; the adapter's `tool_session`
  (Diana's task-owned MCP tools run on the host) is rejected at validation, and
  the scorer refuses any response that carries an `mcp_tool_session` receipt;
- `extra_args` only `--skill PATH`, each a plain, absolute, existing path (no
  `~`, `file:` or surrounding whitespace, which Pi would resolve differently);
- `reuse_workspace`, `reuse_session` and `keep_workspaces` false or absent, so
  no Pi start reads files an earlier agent wrote;
- `PATH` with absolute entries only (Pi is started as a bare `pi` from the task
  workspace, so an empty or relative entry would resolve there); the `pi` it
  finds must resolve to its npm package's declared `bin` entry inside
  `dist/bundle/`; `pi --version` must be an allow-listed release (currently
  1.5.0) and equal the hashed `package.json` version; no `NODE_OPTIONS` and no
  `PI_*` variable other than `PI_CODING_AGENT_DIR`, which must be an existing
  absolute directory without `SYSTEM.md`/`APPEND_SYSTEM.md`, `mcp.json`,
  `oauth.json` or a `settings.json` holding `apiKeys` (Pi's startup migration
  moves both into a new `auth.json` after this check), and whose `auth.json`, if
  present, holds only `api_key` entries (a `key`, an `env` map, or both) with no
  `!`-prefixed value (Pi runs those as host shell commands). Like Pi, Diana
  expands only `~` and `~/`; `~user` (relative for Pi, so inside the workspace)
  and `file:` values are rejected.

The adapter records the loaded recipe file's SHA-256, the composed recipe's
SHA-256, this boundary description (including digests of the Pi package's
`package.json` + `dist/bundle/`, the agent directory's `models.json`,
`settings.json` and `trust.json`, each `--skill` tree, and a secret-free
projection of `auth.json`; `NODE_OPTIONS` as present or absent; invalid `extra_args` values
redacted), the solver model and the SHA-256 of the frozen `main.py`, and refuses an
answer that differs from the frozen file. For a run that qualifies for the
workspace-only label it re-derives the boundary before and after every task and
fails if anything changed since setup. Before any GPU work the scorer re-checks
the recorded boundary and digest; an unverified Apollo response is recorded as
`subject_boundary_unverified` and never evaluated. Scored evidence carries
`subject.boundary: apollo_pi_podman_workspace_only`. Profiling tools (NCU) need
the GPU and are therefore not available on this route.

`auth.json` is held constant through that projection rather than its bytes,
because Pi itself creates the file: a missing file equals the `{}` Pi writes on
its first start. Per provider the projection keeps the entry type and
run-salted digests of its `key` and `env`, so any key, environment or provider
change fails the run. OAuth entries are not admitted: a refresh replaces the
whole entry with provider-specific, server-derived fields (model lists,
normalized endpoints, scopes), which cannot be held constant without mirroring
each provider's refresh code. Use a dedicated agent directory with API keys.

What remains trusted: digests are compared within one run, not against a
published known-good value; the `node` on `PATH` and its version are recorded,
not verified; Pi files outside `dist/bundle/` (other packages it loads lazily)
are not hashed; `models.json`/`settings.json`/`trust.json` are hashed, not
schema-validated (beyond rejecting unreadable JSON and `apiKeys` in
`settings.json`), other agent-directory files (`models-store.json`, `sessions/`,
`bin/`, which Pi prepends to `PATH` for `!command` shells) are not hashed, and
`models.json` may itself use `!command` keys (it is operator-owned and held
constant, not validated); `auth.json` `env` values may point at credentials
resolved elsewhere (for example `AWS_PROFILE` with a `credential_process`, or
`GOOGLE_APPLICATION_CREDENTIALS`), which are accepted as operator trust; other
Pi startup migrations (sessions, `tools/` to `bin/`, keybindings, `commands/` to
`prompts/`) do not write `auth.json` or `models.json`; workspace-level Pi files
(`.pi/settings.json`, `.pi/mcp.json`) the model writes are read only by a later
Pi start, which the no-reuse rule prevents; Pi extensions (and therefore
`mcp.json` servers, which are also rejected outright) stay disabled because
Apollo passes `--no-extensions` when `isolate_discovery` is true, which the label
requires; the host is re-checked
between tasks, not continuously while Pi runs; and the scorer re-validates the
recorded boundary, not the live host. The Pi process itself runs on the host;
only its tool surface is confined.

Scoring is unchanged for both subjects: the same official evaluator, all
workloads, the serial scorer lock, `allow_execution` opt-in and no retries or
extra samples. The `agent_file` prompt is versioned `flashinfer-agent-file-v1`
in evidence, so its results are a separate protocol from Direct. Other harnesses
are rejected before any task runs.

`stage: selected` with `definitions: [NAME, ...]` evaluates an explicit subset.
Every selected definition must be `eligible`; unselected definitions may still be
unreviewed because the run makes no claim about them. `smoke10` and `full` keep
their complete-inventory gate and reject `definitions`.

The optional extra pins upstream to
[`15618a67e8d7b7f49ca61b5ba3b9f26a876d0bee`](https://github.com/flashinfer-ai/flashinfer-bench/tree/15618a67e8d7b7f49ca61b5ba3b9f26a876d0bee).
The actual pinned API is `Benchmark.run_all(dump_traces=False, resume=False)`.
Bundled `BenchmarkConfig.default(use_isolated_runner=True)` supplies official
tolerances, op-specific rules, warmups and timings without local overrides.
The input dataset is not modified. The benchmark is closed in `finally`.

Diana scopes an allocator-lifecycle adapter to its isolated benchmark instance.
After reference profiling and before the candidate subprocess starts, it returns
unused CUDA allocator cache to the device; live inputs and reference outputs
remain available for IPC. It also releases unused cache when a workload is
released, when a reference fails, and when the worker closes. Cleanup is outside
kernel timing and does not change official workloads, trials, tolerances,
evaluation statuses, or scoring. Runtime evidence records the `allocator_policy`.

This addresses a reproduced issue in the pinned upstream runner: sequential
DSA workloads with different shapes retained about 38 GiB in the reference
parent's allocator while only about 1.5 GiB of tensors remained live. An isolated
candidate process cannot reclaim that parent cache. The same sequence reproduces
without Apollo/Pi; the adapter therefore applies to Direct and agent-driven
evaluations alike. It does not resolve a candidate's own compile errors or memory
requirements, or unrelated model-serving latency.

## Preparation (CPU, no model calls)

Use the candidate environment described in the [installation guide](../getting-started/installation.md). Do not substitute the unrelated/older public-index `alphacore` package.
For GPU execution, install the `flashinfer-bench` extra in a dedicated Linux CUDA
environment, retaining the pinned VCS install metadata. The scorer checks this
commit and the visible device before any candidate is requested. CPU inventory,
prompt construction and offline analysis do not import FlashInfer or CUDA.
pip clones the pinned repository with its `thirdparty/cutlass` submodule, which
the Python/Triton scorer does not use; on slow links skip that submodule with
`GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=submodule.thirdparty/cutlass.update
GIT_CONFIG_VALUE_0=none` (the recorded VCS commit is unchanged).

Download an official dataset snapshot separately. Record its immutable source
revision. The expected layout is `definitions/**/*.json`, `workloads/**/*.jsonl`
and any referenced safetensors blobs relative to the snapshot root. Upstream
`solutions/` and `traces/` are never read. Definition references are allowed in
the public prompt; workload records and dataset locations are verifier-private.

```bash
python -m alphadiana.data_preprocess.flashinfer /data/fib inventory-unreviewed.json \
  --dataset-revision EXACT_DATASET_REVISION --target-gpu 'EXACT torch.cuda.get_device_name(0)'
```

The version-2 inventory includes all definitions, workloads, file/blob SHA256s and eligibility
decisions. New inventories are exclusive-create; changed files or added workloads
invalidate the frozen manifest. It is not sufficient to inventory just ten files.
Version-1 manifests remain historical evidence: reopen them with their recorded
Diana version. Create a new version-2 manifest for this adapter; do not rewrite
an existing run's manifest or hash in place.

Review **every definition and all of its workloads** against the selected GPU:
architecture, required dtype/features, dependencies and memory requirements.
Write a decisions JSON keyed by definition name, for example:

```json
{
  "actual_definition_name": {
    "status": "eligible",
    "reason": "Reviewed every workload against DEVICE / VRAM / dependencies; evidence: ..."
  }
}
```

Statuses are `eligible`, `excluded` (hardware incompatibility with a concrete
reason), `dataset_gap` (published workloads or reference absent), `integration_gap`
(adapter cannot handle it), and `unreviewed`. Every decision needs a reason.
Unreviewed or integration-gap entries block launch; they cannot silently become
hardware exclusions. Verified dataset gaps remain in the complete inventory and
report, separately from the supported-set denominator. They do not prevent
evaluating every available supported definition; completing that run does not
claim that missing upstream data was evaluated. Reports include
`inventory_status_counts` as well as each eligibility reason. A
dataset-gap declaration is rejected if neither absence is observed. An eligible
definition needs workloads and reference source.

For large snapshots, optional `--blob-digests pinned-blob-sha256.json` admits a
path-to-SHA256 map from that immutable source (for example its LFS object IDs).
Key it exactly as the workloads' safetensors `path` values; the upstream
snapshot writes them as `./blob/...`, while Hugging Face file listings omit `./`.
This permits a complete inventory before downloading every input. Existing files
must match those hashes. **Every blob needed by the selected stage must exist and
match its hash before task generation**; missing inputs never become exclusions.
Build the final manifest by repeating the command with `--decisions decisions.json`
and a new output name. Keep both inventories. Hardware qualification is manual in
this version; CPU tests do not certify memory fit or GPU capability.

## Ten definitions, then all supported definitions

Copy `configs/experiments/flashinfer_bench/direct.yaml` to a new run configuration. Freeze the
model deployment/weights revision, generation settings, dataset revision, language,
device and prompt before generation. The example's 4096-token limit is a template,
not a measured adequate budget for every operator.
`configs/experiments/flashinfer_bench/qwen38_low.yaml` is a separate generation profile;
do not combine its results with a different frozen protocol.

Set `FIB_DATASET_PATH`, `FIB_MANIFEST_PATH`, `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`
and `OPENAI_API_KEY`. Set `CUDA_VISIBLE_DEVICES` to **one specifically allocated
GPU**; the kernel evaluator is serial, independent of how many GPUs a separate
model-serving process needs. Its name must match the manifest target exactly.

Run the evaluator inside an approved isolated environment. Upstream's isolated
runner means subprocess isolation, **not a security sandbox**; generated code must
not run on a shared host with access to credentials or unrelated data. Provide the
GPU runtime and dependencies beforehand. Only then set `allow_execution: true`.

```bash
python -m examples.flashinfer_direct path/to/frozen-smoke.yaml --model-revision EXACT_MODEL_REVISION
```

This source-checkout example uses Diana's public factories and runner. It records
resolved generation settings (excluding API key/endpoint) and the model revision in
the standard run manifest. The ordinary `alphadiana compute` route also recognizes
the adapter; if using that route, supply equivalent frozen protocol metadata.

`stage: smoke10` chooses ten eligible definitions deterministically, round-robin
across op types in sorted order. It requires at least ten eligible definitions and
always retains all their workloads. Confirm official Traces, artifact completeness
and zero unexplained integration failures. Kernels may be incorrect without failing
the integration acceptance. Then create a **new run_id** with `stage: full`, retaining
the other settings, and import the initial ten results:

```sh
python -m examples.flashinfer_direct path/to/frozen-full.yaml \
  --model-revision EXACT_MODEL_REVISION --reuse-smoke results/SMOKE_RUN_ID.jsonl
```

This checks the same manifest, model revision, resolved generation settings,
language and prompts, reconciles the original evidence, and seeds the new result
file with all ten records, including scored zeros and candidate-format failures.
The ordinary Runner checkpoint generates only the remaining definitions. Repeating
the same command validates the import and resumes; it does not resample the ten.
Duplicate attempts, unscored infrastructure failures, changed evidence or an
unrelated existing destination are rejected before generation. The full inventory
gate still applies to unreviewed eligibility and unresolved adapter support.

The source JSONL and artifact tree remain unchanged and must remain available:
imported records carry their original artifact root and source JSONL SHA256.
Offline full reporting verifies these references and reports `reused_definitions`.
The import also rebuilds the standard per-task JSON views from the canonical
JSONL. If writing a derived view fails, repeat the same command to restore the
views without appending attempts or calling the model again.
Python callers can use `alphadiana.workflows.flashinfer.prepare_full_run` with the
resolved configuration from `execution.configuration(**components)` before compute.

Full means every hardware-eligible definition, not a fixed 50. Do not reuse a run
ID after changing inventory, stage, model or language. A full run without
`--reuse-smoke` is a separate from-scratch cohort, not the staged continuation.

## Evidence, metrics and offline handoff

### Optional 128k non-thinking experiment

`configs/experiments/flashinfer_bench/qwen38_no_thinking_128k.yaml` is a new smoke10 profile:
`max_tokens: 131072`, `chat_template_kwargs.enable_thinking: false`, and no
`reasoning_effort` override. Both `request_timeout` and `stream_total_timeout`
are explicitly `null`, disabling Diana's HTTP and total streaming deadlines.
The old 300-second client limit belonged to the 4k profile, not the official
evaluator. Omitting the fields would retain defaults rather than disabling them.
The 131072-token limit remains an output cap, not a required response length.
Other sampling settings remain unchanged; this does not reconfigure external
services or the official evaluator.

Use a new run ID and do not import the old 4k/thinking smoke: those generation
protocols differ. The template alone provides no live-generation or GPU-scoring qualification. Execution opt-in remains disabled until the intended isolated
environment and service are checked.

This profile sets `max_concurrent: 10`: up to ten Direct generation requests can
overlap. The Runner has ten in-flight task slots; a finished generation waits for
the shared scorer's lock before official evaluation. Waiting tasks retain their
slots, providing backpressure instead of an unbounded candidate queue. A freed
slot admits the next definition. Only one official evaluation (including cleanup)
can run at a time within this Runner, even if other tasks are still generating.

`scoring_queue_time_sec` records the wait separately from `evaluation_wall_time_sec`
and the official latency measurements. The same lock protects runtime validation
and is released on scoring failure; no automatic retry or extra sample is added.
This is coordination within one run, not a reservation across independent
processes. The operator must still isolate the evaluator GPU from model serving
and other GPU jobs. Historical single-task profiles remain unchanged.

### Saved artifacts

The standard ResultStore retains prompts, final/raw model output, request messages,
response envelope, usage, generation time and task metadata. Per-task workspace
artifacts under `flashinfer/` include `inventory.json`, `definition.json`,
`workloads.json`, `solution.json`, `main.py`, `traces.json`, `evaluation.json`.
The inventory artifact is a compact snapshot (eligibility, file hashes, definition
counts); archive the original full manifest beside the run for offline reporting.
Format failures have evaluation evidence but no fabricated Solution/Trace.
Runtime failures retain the candidate, an empty trace file and exception details.
Successful official calls retain full trace logs/environments and resolved evaluator
configuration. Generation and evaluation wall time are separate. Compilation time
is `null`: upstream does not expose a separate compile duration, so evaluation wall
time includes compilation. Do not interpret missing duration as zero.

Definition score is 1 only when every workload passes; definite numerical/shape/dtype
failures score 0. Missing, duplicate, mismatched or malformed traces are unscored
integration failures. Upstream `COMPILE_ERROR`, `RUNTIME_ERROR`, `TIMEOUT` remain
unclassified execution failures with logs, not automatic candidate-incorrect labels.
Manual diagnosis must separate these before declaring real acceptance complete.
Empty/truncated final responses are not repaired using reasoning or another source.

```bash
python -m alphadiana.analysis.flashinfer results RUN_ID manifest.json report.json --stage smoke10
```

This performs no generation or scoring. It uses the last persisted attempt per
sample, never the best score. Corrupt JSONL is rejected. Saved candidates are
reconstructed from their final outputs, and official Trace identities, workload
contents, statuses and performance are re-summarized without executing kernels.
Any disagreement with the saved evaluation summary or score rejects the report,
even when the number of traces is unchanged. The report includes the
full inventory/eligibility denominator, missing tasks/workloads, statuses, correctness
categories, per-workload latency/reference/speedup, definition all-workload coverage,
and geometric mean speedup **only for fully passing definitions**, paired with that
coverage. Keep failed and missing records alongside performance; a fast subset is
not full-set success.

## CPU validation and outstanding acceptance

Run the focused suite:

```bash
PYTHONUTF8=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q -p no:cacheprovider tests/unit/benchmarks/test_flashinfer_bench.py
```

It covers inventory drift, blob hashing/traversal, eligibility, diverse/full
selection, public projection, source normalization, malformed/missing/foreign
traces, outcome classification, opt-in preflight, Direct-to-ResultStore ten-task
simulation and offline re-open without a second generation/evaluation call.

For each candidate, retain the complete inventory and all outcomes, including
failed generation, missing workloads and unfinished checkpoints. CPU fixtures
prove the tested integration paths only. Live kernel correctness, performance
and full supported-set coverage require their own recorded GPU execution.
