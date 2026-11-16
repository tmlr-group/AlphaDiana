# FlashInfer 128k staged run, 2026-11-16

Refs [#148](https://github.com/tmlr-group/AlphaDiana/issues/148) and
[PR #239](https://github.com/tmlr-group/AlphaDiana/pull/239).
This is a new Direct cohort, authorized on November 16. It does not reuse the
older 4k/thinking smoke. PR #239 was still open when this run started.

## Frozen settings and scope

The source profile is
[`qwen38_no_thinking_128k.yaml`](../../configs/flashinfer_bench/qwen38_no_thinking_128k.yaml).

| Setting | Value |
| --- | --- |
| Agent | Direct (`direct_llm` 1.0); no iterative repair |
| Model | `qwen3.8-27b-fp8` |
| Weights | `017b9c7af6b5689d5dd426a76e0bc077eb5ca20a` |
| Completion cap | 131072 tokens |
| Thinking | `chat_template_kwargs.enable_thinking: false` |
| Sampling | temperature 1.0, top_p 0.95, top_k 20, seed 0; remaining fields in YAML |
| Client deadlines | `request_timeout: null`, `stream_total_timeout: null` |
| Generation | 10 task slots; one candidate per definition; zero retries |
| Official scoring | Serial on gpu-host-1 physical GPU 0, 40 GB; unchanged official rules |
| Existing model services | gpu-host-1 remote ports 18952 and 18953, round-robin |
| Dataset | `flashinfer-ai/flashinfer-trace@da915083d4c7c5e61aa3005e3d17ae488e0fc71c` |
| FlashInfer-Bench | `15618a67e8d7b7f49ca61b5ba3b9f26a876d0bee` |

The inventory accounts for 190 definitions: **87 supported**, 23 hardware
exclusions, and 80 observed upstream data gaps (79 without workloads and one
without a reference). The supported set contains **3159 workloads**. Ten smoke
definitions cover 371 workloads. A subsequent full run imports those exact ten
results, including incorrect kernels, and generates the remaining **77**.
Missing upstream data stays visible; it is not claimed as evaluated or relabeled
as a hardware exclusion. Unreviewed eligibility or missing adapter support still
blocks selection.

## Implementation and validation

Runtime source: `76c79767adcd360b4b91ce040353da559eca3ce9`, preserving zongze's
preceding commits through `76ebef988e303a236bd5683de5343cd65d4cc47c`.

- Focused Linux source checks: **172 passed** (FlashInfer, Direct provider,
  prepared datasets, contracts, layer boundaries, result paths and committed
  failure handling).
- Non-editable wheel checks outside the source checkout: **73 passed**. Only
  examples, configurations and tests were copied into the external test root;
  Diana/Core imported from site-packages, with `PYTHONPATH` unset.
- Changed Python files pass Ruff and format checks. GPU-container imports confirm
  Diana 0.2.3 / Core 0.1.4 from the new wheel overlay and exactly one A100 visible.
- Diana wheel SHA256:
  `6ce03633a915e6a3c0ddc66b1b46ca33a6702c700c71b84cc65a783163b4d3c5b`.
- Core wheel SHA256:
  `386ef8e25800fcdf19a64c7b471dc43282ced99ac741bd655e6b68f03f6002d8`.

These are focused compatibility checks, not a new full repository qualification.

| Problem | Resolution or current handling |
| --- | --- |
| Full selection blocked by already verified upstream data gaps | Evaluate all supported definitions while retaining the full inventory, reasons and status counts. Regression tests retain the integration/unreviewed blockers. |
| Trace-corruption regression depended on directory order | Mutate the canonical record's declared trace instead of an arbitrary task-view copy. Initial failure and corrected check logs are retained. |
| gpu-host-1 cannot reach the public dataset endpoint | Download only the pinned missing inputs locally; check SHA256 locally and again in remote staging. No active smoke input is replaced. |
| New generation setting not yet broadly validated | New smoke10 runs before expansion. No claims about full Pi coverage or full-set correctness. |

## Run handoff

All remote artifacts are under:

```text
/data/tian/diana-flashinfer-148-20261116-full/
```

- `identity.json`: model/deployment identity, GPU UUID, wheel and config hashes.
- `frozen-smoke10.yaml`, `frozen-full.yaml`: resolved configurations.
- `run-smoke10/`: model-call audit, command, logs, canonical results and report.
- `run-full/`: created only when the continuation gates pass.
- `source-tests-supported.xml`, `installed-tests.xml`: CPU validation evidence.
- `download-plan.json`: exact missing input paths, lengths and SHA256s.
- `pending-inputs/`: verified incoming data, separate from the smoke dataset.
- `chain-status.json`, `full-chain.log`: staged execution state and failure reason.

The isolated evaluator has no network or host credentials. A restricted Unix
socket relay checks the frozen wire settings and caps model calls at 10 for smoke
and 77 for the continuation. Model-serving GPUs and services remain unchanged.

The one-shot `advance_full.py` waits at most six hours for preparation. It requires
all ten single-attempt records to finish with `stop`, valid scoring and official
trace reconciliation. It allows numerical/compilation candidate failures and
does not require ten correct kernels. Truncation, format/transport or infrastructure
failures stop expansion for inspection. All selected input hashes must verify
before `run_host.py full` can start. No automatic retries or recurring audit are
installed. The actual public recipe performs strict smoke reuse.

At the checkpoint **2026-11-16 05:12 UTC (server clock)**, ten model requests had
been accepted and two definitions had finished: fused-add RMSNorm passed all
seven workloads; GEMM had a valid official score with some incorrect workloads.
Both generations ended with `stop` and retained source. Eight tasks and the
full-set continuation were still pending. This is an early checkpoint, not a
ten-task or full-set completion claim.

The missing inputs total 23,626,336,076 bytes. Local transfer helpers are bounded,
SHA-verified and resumable; the workstation/network must remain available until
the transfer finishes. The full continuation is waiting for both smoke and inputs.
Tuesday is a target, not a measured completion-time guarantee.

Inspect state with the small `chain-status.json` file and canonical result counts.
Do not relaunch into an existing output directory or resample failed candidates.
Offline full replay needs the retained smoke tree mounted at `/smoke`, matching
the saved container command and imported artifact references.
