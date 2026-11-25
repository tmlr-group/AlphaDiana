# FlashInfer-Bench Direct baseline (#148)

Status: real gpu-host-1 Direct and Pi GEMM diagnostics have run. See the
[November 13 live record](../validation/flashinfer-bench-a100-20261113.md) for measured settings,
official GPU outcomes and ten-definition acceptance status. The issue remains
open; CPU fixture passes are not kernel correctness/performance results.

## Contract and scope

`flashinfer_bench` is both a benchmark and a scorer registry key. Each task is one
official Definition. Direct generates one single-file Python/Triton candidate;
the scorer wraps it in an official Solution and evaluates every workload for that
definition. No repair loop, training, extra sampling or imported optimized
solutions. C++/CUDA/TileLang source packaging is not implemented in this first
Python/Triton baseline; selecting another language fails explicitly.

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

Use an approved Diana/Core environment as described in the repository installation
guide. Do not substitute the unrelated/older public-index `alphacore` package.
For GPU execution, install the `flashinfer-bench` extra in a dedicated Linux CUDA
environment, retaining the pinned VCS install metadata. The scorer checks this
commit and the visible device before any candidate is requested. CPU inventory,
prompt construction and offline analysis do not import FlashInfer or CUDA.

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
`configs/experiments/flashinfer_bench/qwen38_low.yaml` records the measured GEMM setting; its
real ten-task limitations are documented in the November 13 live record.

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
protocols differ. This template has not been validated with live generation or
GPU scoring. Execution opt-in remains disabled until the intended isolated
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

The live follow-up has completed the official GPU installation, pinned inventory,
hardware review, repeated GEMM/Pi source diagnostics and a real ten-definition
run with offline artifact reconciliation. Outstanding: reliable source completion
across the longer operators, the full supported-set run, the documented dataset
gaps and qualification of the approved release-package combination. The ten-task
run preserved eight generation failures and evaluated 32/371 workloads; it is not
a claim of complete GPU workload coverage.
Core repository access is now available; the public Runner and installed Diana
wheel passed CPU checks with Core built from the pinned source (see November 13
below). The approved GHCR wheel is still inaccessible to this account, so this is
not qualification of the approved multi-package artifact combination. No Core
replacement or dependency-pin change was introduced.

### Recorded local validation, 2026-11-11

Base: Diana `40bcee3f6aaeaaad42446616b51aab5de5a3c791`. Windows, Python 3.11.9,
pytest 8.3.3, pydantic 2.9.2, Ruff 0.17.4. These are local CPU checks, not the
repository's separate approved Python 3.10/3.13 release qualification.

- Source suite: **51 passed, 1 deselected**, combining the FlashInfer suite,
  `test_direct_llm_provider_parameters.py`, and `test_repository_layout.py`.
  The deselected `test_public_example_runs_real_scoring_and_resume` was executed
  separately on this branch and an untouched export of the base commit: both
  fail with `ModuleNotFoundError: alphacore`. It is an environment prerequisite,
  not a passing/skipped integration check.
- Built a non-editable wheel and installed it in a separate venv. Outside the
  source directory, isolated Python imports resolved to that venv's site-packages.
  The installed capability suite: **44 passed, 1 deselected**; only the
  source-checkout example recipe test was deselected because examples are not
  wheel contents. The venv inherits ordinary host test libraries; it is not a
  fully qualified six-package installation.
- Wheel SHA256:
  `2faf39a80d07d402d36358fb291688dfdbd0de5eaef23f67eb89f6caf76352db`.
- Ruff passes on the new modules/tests/example and lazy data-preprocessing export.
  The two existing registry/composition files retain **70 baseline diagnostics,
  zero added diagnostics**; unrelated lint cleanup was not included.
- `git diff --check` passes. No model endpoint, CUDA evaluation, container execution
  or remote experiment was started.

### Initial Core and endpoint-only phase, 2026-11-13

Runtime source: Diana `0d6419d977e9c936a4ac62a847cdc7fa500b8f1a`, with only
additional CPU tests in this follow-up. Core source:
`4d84ce1304900793138bf1a73a79ce4818eee0d8`, version 0.1.1. The locally built Core
wheel SHA256 is `6eeab5540a2e603b48f57cba6bddff00d5fc175329660c784ba3900fc00b5b95`;
it differs from the approved release wheel and is identified as a source build.
The installed Diana wheel is the same one recorded above.

- Windows: **51 passed, 1 failed** after Core installation. The previously blocked
  public example now reaches Core's `FileLease`, which requires POSIX `flock`.
  Windows therefore cannot qualify the canonical Runner. No lock replacement or
  skipped-failure claim was used to obtain the Linux result.
- gpu-host-1, independent Python 3.10.12 CPU venv, `CUDA_VISIBLE_DEVICES=''`:
  **54 passed** in the FlashInfer, Direct provider-parameter and repository-layout
  suites. The two added cases use the real public factories, configuration
  validation, FileLease, Runner and ResultStore; only the model and official CUDA
  evaluator are test doubles. They verify preflight rejection before a model
  request, ten-definition/twenty-workload fixture accounting, and resume without
  another generation or evaluation call.
- Non-editable installed Diana/Core wheels, outside the source tree using
  `python -I`: **46 passed, 1 deselected**. The deselected source-only recipe test
  is covered by the source suite. Both imports resolve to the venv's site-packages.
  The installed public example also produces one correct fixture record and
  resumes with exactly one subject call and unchanged evidence.

Source command (the venv's dependency export is retained with the evidence):

```bash
PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 CUDA_VISIBLE_DEVICES='' \
python -m pytest -q -p no:cacheprovider \
  tests/unit/benchmarks/test_flashinfer_bench.py \
  tests/unit/harness/test_direct_llm_provider_parameters.py \
  tests/contracts/test_repository_layout.py
```

Four real Direct requests used existing **gpu-host-1 ports 18950 and 18951**, model
`qwen3.8-27b-fp8`. `/v1/models` advertises snapshot
`017b9c7af6b5689d5dd426a76e0bc077eb5ca20a` and context 262144; these are provider
claims, not an independent hash of the running weights. Temperature was zero,
thinking defaults were unchanged, concurrency was one and retries were zero.

| Request, once per port | Output cap | Observed on both ports |
| --- | ---: | --- |
| `2 + 3` canary (non-streaming on 18950, streaming on 18951) | 128 | `stop`, final `5`, 18 completion tokens |
| Public upstream `gemm_n4096_k4096` definition, streaming Direct | 4096 | `length`, 4096 completion tokens, empty final content |

The GEMM definition comes from the pinned upstream repository's FFI example;
no optimized solution was read. This tests a real prompt, not the ten-definition
dataset or its full coverage. The scorer's source parser rejects both truncated
responses without executing or substituting reasoning. Total completion usage was
8228 tokens. **At this initial phase, no generated kernel had been executed and
no official GPU score existed.** The subsequent real evaluation is recorded in
[the live handoff](../validation/flashinfer-bench-a100-20261113.md).
The 4096-token template remains unqualified for this model's default thinking;
these two samples do not establish whether a different frozen setting would work.

gpu-host-2 was not verified: the historical SSH address presents a changed host key,
and direct HTTP probes did not return a usable response. Its key/configuration was
not replaced. No model service was changed, no extra GPU was allocated, and the
test-only local SSH forwards were closed after the requests.

Compact identities, commands, dependency inventory and evidence hashes are in
[`flashinfer-bench-validation-20261113.json`](../validation/flashinfer-bench-validation-20261113.json).
Raw local responses/JUnit live under `.venv/live-probe-20261113-run2/` and
`.venv/linux-evidence-20261113/`; remote CPU evidence is under
`gpu-host-1:/data/tian/diana-flashinfer-148-20261113/cpu/` (moved from the original
home-directory location when root storage filled). These paths are retained for handoff,
not packaged benchmark results. GPU ten-definition/full-set acceptance remains
separate from this CPU and model-transport verification.
