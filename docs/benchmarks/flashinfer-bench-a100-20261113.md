# gpu-host-1 live validation and handoff, 2026-11-13

Work item: [issue #148](https://github.com/tmlr-group/AlphaDiana/issues/148).
Branch: `feat/flashinfer-bench-148`. No PR had been opened as of this dated run.
This record separates source completion, native Pi integration, official kernel
correctness and smoke acceptance.

## Measured results

The same real `gemm_n4096_k4096` prompt at 4096 completion tokens:

| Setting | Final source | Completion tokens |
| --- | --- | --- |
| Default xhigh, temperature 0, earlier calls on both ports | truncated, empty final | 4096 each |
| Explicit xhigh, temperature 1 | truncated, empty final | 4096 |
| Explicit low, temperature 0 | stop, valid source | 4012 |
| Explicit low, temperature 1, seeds 0/1/2/3 | 4/4 stop and valid source | 2649 / 3302 / 3193 / 2759 |

Thinking remained enabled. No completion-budget increase, reasoning-text extraction
or workspace substitution was used. The model's chat template defaults to xhigh;
explicit low changes reasoning allocation within the same cap. Temperature alone
did not resolve the tested xhigh case. Four successful GEMM samples are limited
evidence of repeatability, not proof that all definitions fit 4k.

Pi 0.85.1, Node 22.19.0, actual `PiAgent` and disposable rootless Podman:

- A real bash `python3 -c "print(2+3)"` call followed by final `5`: stop,
  110 completion tokens, about 4.6 seconds.
- Two GEMM runs wrote `main.py`, passed bash `py_compile`, and returned a valid
  source block, but added prose. These fail a source-only response contract.
- After making the **system prompt** require only the complete final source,
  two independent runs passed tools, syntax and final-source format: about
  32/56 seconds, 1836/3292 aggregate completion tokens. Max 4096 per assistant
  response, four turns, 300 seconds/task, bash 30 seconds. Aggregate episode
  usage and per-response cap are different quantities.
- A recording relay confirmed actual requests contained
  `chat_template_kwargs: {enable_thinking: true, reasoning_effort: low}` and
  `max_completion_tokens: 4096`. This was not inferred only from a YAML setting.

Pi config uses `reasoning: low`, `thinking_level_map: {low: low}`, and
`model_compat: {supportsDeveloperRole: false, supportsReasoningEffort: true,
thinkingFormat: chat-template, chatTemplateKwargs: {enable_thinking: true,
reasoning_effort: low}}`. Pi's strict system prompt also permits tool work before
requiring source-only final output. These are separate Pi diagnostics; the initial
ten-definition baseline still uses Direct as required by the issue.

Both the first low/temperature-1 Direct candidate and the first strict Pi candidate
were evaluated on **all 43 official GEMM workloads**: each had 36 PASSED and seven
INCORRECT_NUMERICAL, zero missing traces or execution/integration failures. Neither
is an all-workload pass. Preserve both failures; do not select the best seed.

A separate, unscored M=256 FP64 comparison found a precision issue in this runtime:
PyTorch defaults to `allow_fp16_reduced_precision_reduction=True`. The original
Torch reference differed from FP64 by up to 0.25; 1575 elements exceeded
`0.01 + 0.01*abs(reference)`. The generated Triton candidate and Torch with reduced
precision disabled each had zero such elements against FP64 (max absolute 0.125).
This explains a source of the observed disagreement, not a replacement official
score or proof about every failed workload. Official runs retain their original
defaults and tolerances. Any precision-policy change requires a new declared
experiment; never silently repair past traces.

## Ten-definition smoke

The frozen `flashinfer-smoke10-low-20261113` run completed with exit 0 and
exactly ten model calls, no retries, 36,750 completion tokens. All ten canonical
records were reopened in a CPU-only process, without importing CUDA or the
FlashInfer runtime. Final-source packaging, every observed official Trace,
recorded judgments and the offline report agree.

| Outcome | Definitions | Workloads |
| --- | ---: | ---: |
| Generated valid source and evaluated all workloads | 2 | 32 evaluated: 29 PASSED, 3 INCORRECT_NUMERICAL |
| Generation exhausted 4096 tokens with no final source | 8 | 339 NOT_EVALUATED |
| Definition passed every official workload | 1 (fused RMSNorm) | 7 |
| Infrastructure / adapter / unclassified execution failures | 0 | 0 observed |

The other evaluated definition was `gemm_n128_k2048` (22/25 passed). The eight
generation failures remain zeros at definition level; their unevaluated workloads
are not mislabeled as kernel failures or passes. This validates persistence and
scoring for observed paths but does **not** establish a generally reliable 4k
source-generation setting or full workload coverage. Low effort alone was
insufficient for the longer operator prompts.

Pinned dataset `flashinfer-ai/flashinfer-trace` revision
`da915083d4c7c5e61aa3005e3d17ae488e0fc71c`: 190 definitions, 111 workload files.
79 definitions lack workloads; one additional definition lacks reference source.
They are 80 explicit dataset gaps, not hardware exclusions. Static A100 review
has 87 eligible definitions and 23 hardware exclusions (21 higher-architecture
tags and two official-reference memory overflows). The official evaluator retains
three trial input sets, which matters for those large paged-attention exclusions.

The deterministic smoke selects ten op-diverse definitions, **371 workloads**,
339 required blob files (2,218,859,860 bytes). All definitions and all referenced
blob hashes are inventoried; only selected blobs need local materialization.
Manifest v2 canonical content digest:
`b7c3689a11e7318dabfb66afd683c492b5b59bd458f406e0642c3ff2c8b453df`.
Manifest file-byte SHA256: `81274aad201e8d6ca5660677251eaff28541a097e945354351164d712dd42ca0`.
Full-set acceptance remains blocked by the documented source data gaps.

## Bounded follow-up on complex-task truncation

The original smoke is immutable. Six additional source-only diagnostics were
performed in separate directories; none were scored or substituted into it.
All retained thinking, temperature 1, low effort, 4096 total tokens and zero retries.
The serving vLLM supports a separate `thinking_token_budget=1024`, which forces
the reasoning end delimiter within that total; this is a new declared protocol.

| Original problem / seed | 1024 thinking cap, original prompt | Same cap, stricter source-only system prompt |
| --- | --- | --- |
| DSA / 0 | stop, strict source accepted, 2862 tokens | not requested |
| DSA / 1 | stop, code plus preface rejected, 2528 tokens | length, source incomplete, 4096 tokens |
| GDN / 0 | length, code fragment/incomplete source, 4096 tokens | stop, strict source accepted, 2582 tokens |
| GDN / 1 | stop, strict source accepted, 2471 tokens | not requested |

The four cap-only requests used 11,957 completion tokens; the two prompt contrasts
used 6,678. API final content equals Diana's saved raw output in all four cap-only
responses. The GDN failure's reasoning contained an open code fence and its final
content began with a code fragment. This is evidence of an unhelpful forced
reasoning/source boundary in that sample, not adapter content clipping.

The cap changed empty-final failures into nonempty final output, but it did not
establish reliable complete source across these operators. The stronger prompt
helped GDN and failed DSA. Do not recommend this combination as generally stable,
raise its token budget automatically, or repeat the full set to select passing
candidates. The demonstrated GEMM setting and native Pi checks above remain
valid within their stated scope. The public `qwen38_low.yaml` preserves that
measured baseline, not a claim that all ten operators reliably fit 4k.

## Reproduction and resource boundaries

Remote root: `/data/tian/diana-flashinfer-148-20261113` on `gpu-host-1`.
Model: existing `127.0.0.1:18950`, ID `qwen3.8-27b-fp8`, weights snapshot
`017b9c7af6b5689d5dd426a76e0bc077eb5ca20a`. The existing services on GPUs 0–3
were not changed. Kernel evaluator: physical GPU4 only, UUID
`GPU-e2a7ae61-2bc9-367d-ea04-804c365265c7`, NVIDIA A100-PCIE-40GB, sm80.

Official FlashInfer source pin:
`15618a67e8d7b7f49ca61b5ba3b9f26a876d0bee`; its VCS metadata is checked at runtime.
Evaluator: Torch 2.10.0+cu128, Triton 3.6.0, FlashInfer Python 0.6.6, Python 3.11.15.
The separate existing model service uses vLLM 0.23.0 and Python 3.10.20, confirmed
from its running interpreter; do not infer its version from the evaluator environment.
CUPTI is absent: the official timing helper uses its built-in CUDA-event fallback.
Record this timing mode; do not mix it silently with CUPTI runs.
Core is the previously recorded source-built 0.1.1 wheel, not the approved GHCR
release combination. A successful experiment is not release qualification.

The root filesystem filled during initial preparation. One first diagnostic
response could not be persisted and has unknown outcome; it is retained under
`disk-full-failed`, not counted as a pass. Only this task's directories were moved
from `/home/tiancheng` to `/data`; old CPU evidence is now under `cpu/`.
Podman 3.4.4 ignored `graphroot` in the rootless config, so use the explicit wrapper
`bin/podman` with `--root .../container-storage --runroot /run/user/1017/diana148`.
The resolved store was verified before the successful builds. Do not prune shared
images or change other users' storage to address this.

GPU image ID: `sha256:cd7a82ae2857d023c1489f2d9aa8b27a39d1b5e14c0e6748f62b64315bb88aa4`.
Pi image ID: `sha256:2fd79012d3e6d28834dc581b6c65bdc1970beed133f451c92cfbfc1f11a472d8`.
Pi dependencies were downloaded against the repository lock's integrity hashes,
then unpacked at the exact lock paths without lifecycle scripts because npm access
from the server timed out. Node's official SHA256 was verified. No runtime source
patch was needed for the measured Pi behavior.

Saved replay material under the remote root:

- `diagnostic/setting-diagnostic/`: frozen requests, raw responses, source and repeated settings.
- `pi-live-diagnostic-v4/`, `pi-gemm-diagnostic/`, `pi-gemm-strict-diagnostic/`,
  `pi-gemm-strict-repeat/`: native events, final text, tool outputs, request-parameter audit.
- `gemm-gpu-diagnostic/`, `pi-gemm-gpu-diagnostic/`: original candidates, official
  configuration, full traces and all-workload summaries.
- `gemm-precision-diagnostic/`: separate FP64 diagnostic, explicitly not a score.
- `smoke10-low-20261113/`: canonical results, full offline report, model-call audit,
  and `reconciled-audit.json` verifying exact candidate/Trace/result agreement.
- `thinking-cap-diagnostic-20261113/`, `thinking-cap-strict-diagnostic-20261113/`:
  six bounded follow-ups with requests, raw responses, manifests and failures preserved.
- `dataset/`, `frozen-smoke10.yaml`, `smoke_host.py`, `smoke_container.py`:
  immutable smoke inputs and launcher. The GPU container has no network and no
  host credentials. Its only model access is an owner-only Unix socket relay,
  restricted to the chosen model, 4096 tokens/request and ten requests total.

The completed run released GPU4 (0 MiB), left no owned GPU container running, and
both existing model services still returned HTTP 200 with their original PIDs.

Run only after rechecking GPU4 is free and validating every selected blob. Launch
the frozen file with the saved `smoke_host.py`; use a new output directory/run ID
for any new attempt or changed setting. It invokes the unchanged public example,
Runner, official scorer and ResultStore. Do not start a second copy or regenerate
failed candidates. Keep the original output and offline report for handoff.

## Code validation for the inventory follow-up

The adapter now keeps source data gaps explicit and permits a complete inventory
from pinned blob SHA256s. Selected missing/changed blobs still fail before model
generation. Full mode rejects dataset gaps. Regression tests cover these boundaries.
Linux source FlashInfer/Direct suite: **50 passed**. Installed wheel, outside source:
**48 passed, 1 deselected** (source-only example covered in the source suite).
Ruff and whitespace checks pass. New wheel SHA256:
`9f78354e5c4082aa2834b1811c4c2139d4f0f0b2016e7c64742c3edb5364fefe`.
These CPU results remain distinct from the real GPU evidence above.

## Concise problem ledger

| Problem | Evidence / solution or current limit |
| --- | --- |
| GEMM spends the entire cap thinking | Default/xhigh fails at 4k; explicit low + temperature 1 returns source for four GEMM seeds. Thinking remains enabled. |
| Low effort is insufficient for longer operators | Eight smoke tasks reached length. A 1024 thinking cap gave strict source in 2/4 diagnostics; a stronger prompt gave 1/2. No universal stable setting demonstrated. |
| Pi returns prose around otherwise valid source | Source-only system instruction: two real native runs pass the strict final-source contract and tools. |
| Official GEMM numerical mismatch | Direct and Pi each 36/43; separate FP64 comparison identifies reduced-precision reference disagreement on one sample. Original official scores remain unchanged. |
| Dataset is not executable in its entirety | 80 source data gaps remain explicit; 23 predeclared hardware exclusions. Schema v2 permits the ten-task smoke but blocks full acceptance. |
| Full blob inventory is larger than needed for smoke | Pin every referenced blob hash; materialize and rehash all selected inputs before generation. Missing/corrupt selected input is rejected. |
| Root disk / rootless Podman storage | Move only this task to /data and use explicit --root/--runroot. Do not modify shared storage or services. |
| Pi dependency bootstrap | Exact lock-integrity tarballs, Node 22.19.0, no lifecycle scripts; actual bash and GEMM tools verified. |
| Release package permission | Core source-built wheel is usable for this experiment; approved GHCR combination is still unverified. |
