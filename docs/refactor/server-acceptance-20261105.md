# Linux acceptance progress — 2026-11-05

This checkpoint records the approved original-FP8 inference scope. BF16 conversion
and all SFT/GRPO training are deferred by the owner and have not passed. The six
refactor/server issues remain open; final integration and actual-main checks are
pending. This documentation update preserves the frozen runtime test baseline.

## Current follow-up results

The active work remains T3/T6 (Linux contracts and defect repair). T4 is partial:
Diana direct/service and Apollo Bio passed their selected original-FP8 flows;
Apollo Robotics failed its model stopping/final-answer contract. T7 normal
integration and T8 acceptance/closure have not started. These results do not
qualify all Linux rows or actual main.

The current Hebe candidate manifest is
`23741290d13dcb7e9a7e4c9880fb275231e9506cd431794158878f0fd9459b2c`.
Its new wheel is
`3cc5e3f3d7e70f711c13bf8555a54bba7088ea73d7bce2234a900b538acb6d67`,
built reproducibly from `9dee678b3c141917f63fd0a808d3b2e36f4bbc8f`.
All five other provider rows are unchanged. Fresh Mac Python 3.10/3.13 profiles
each passed 145 trust checks plus 14 namespace contracts with zero skips.
This candidate remains unpromoted; the earlier manifest below is retained as
historical identity, not relabeled.

- A fresh Core/Diana/CLI environment passed the unchanged 72 Diana ownership and
  failure tests plus 23 distinct installed CLI/provider/service-owner cases,
  zero failures/errors/skips. The earlier 71-pass/one-missing-CLI result remains
  recorded, and the standalone Diana environment is unchanged.
- A separate Core/Diana/new-Hebe environment passed two original Hebe-owned
  science/private-authority and ignored-constructor tests using the actual Diana
  NativePythonRunner. These do not qualify the Hebe namespace adapter.
- New-Hebe standalone Linux checks passed the original four cases with exact
  Core/Hebe-only installation. Namespace runtime assembly then refused a host
  `sitecustomize.py` symlink outside the standard-library root; the eight namespace
  cases did not start. A separate assembly correction is being prepared because
  this runner already uses isolated Python with site initialization disabled.
  Other escaping aliases remain forbidden; no product assertion is relaxed.
- Apollo's first actual Bio attempt failed because the model wrapped JSON in
  Markdown fences. Recipe commit `c6dd710ef7b8e45e5a14ee6c0559e6fdd0668137`
  made the existing raw-JSON requirement explicit. Strict parsing, numerical
  oracles, budgets and installed product bytes stayed unchanged. The second Bio
  attempt passed two real requests and actual RDKit execution.
- In that second campaign, Robotics reached the physical target on its second
  control action but continued requesting tools and exhausted four model turns
  without a final answer. Only three actions/300 simulator steps ran; the fourth
  tool request was correctly refused before execution. The whole campaign remains
  failed. The Bio sub-result is preserved separately, and no answer is synthesized
  from observations. Owned cleanup passed and all 81 model files stayed unchanged.

| Follow-up evidence | SHA-256 |
| --- | --- |
| `diana-cpu-failure-02/receipt.json` | `ea9ea5b16b2237b256e5dc424045315d1d40a7069ca263240dfedb75100087a1` |
| `hebe-diana-science-01/receipt.json` | `3eba7e3264e2660bb7793ee3216b5f46a0df702a3dc6090b15a3372977e27c95` |
| `hebe-namespace-linux-01/receipt.json` | `42a4694b614052a36f142b964442fdea67b05f9217e44dff1af26e4d7026ca35` |
| `apollo-original-fp8-bio-robotics-02/runtime.json` (failed campaign) | `f8ae26cbf48f3273363890117462d58c23665adaa06e55258250e751d6dd50d1` |
| `apollo-original-fp8-bio-robotics-02/bio/report.json` (passed subset) | `3ec524bf1d81b7470d37d6d545682086144abc4f0da7e98fcd9311b80b34ec5f` |
| `apollo-original-fp8-bio-robotics-02/robotics/report.json` (failed subset) | `2a8c92b1c2f73a1df3d856d412c7d3fd72452af0182f9a8d2b2ece2d2f811ced` |

GUI HTTP preparation, namespace qualification, remaining native/provider rows,
Pi/container/Conda prerequisites and hosted CI remain separate open work. No
training, final merge, issue closure or full Linux acceptance is claimed.

## Earlier frozen execution baseline

| Repository | Tested PR head |
| --- | --- |
| Core #12 | `d0addd7d81a4dd9698b881923069c60ed4743a3e` |
| Apollo #654 | `2cd297bffbb01bb9bfe61728c6cf0f860353b745` |
| Diana #140 | `5c591025d156129a78e7678c2b582622f23c9bb4` |
| Hebe #71 | `5bab8f08b1e65ecc0b8087a6f176bea0746fedc6` |

The earlier runtime candidate manifest is
`37335492f8065be88404455fbf936c9b71cd4184b2419762a0096b60f6c7398a`.
It remains a candidate. Core/Diana CPU tests use their authenticated subset under
manifest `698b3c6fe6529d176e62c9a67fd5d6800bc59008efd001c247854915e23a36ba`;
those two wheel hashes equal the final candidate. The canonical validator and
installed archive/RECORD checks remain unchanged. First-party packages use only
offline wheels; fixed third-party PyPI downloads are hash-checked.

## Passed evidence

- Original FP8 base admission passed on the two approved A100 40 GB GPUs with
  vLLM 0.19.1, Torch 2.10.0/CUDA 12.8 and Transformers 5.10.2. The actual path is
  Marlin W8A16, original FP8 weights with BF16 activations. This is not a native
  A100 FP8 arithmetic claim. Six requests established numeric output and finite
  token logprobs, automatic tool round trip, JSON output, actual SSE cancellation
  with a matching request-ID abort witness, settled generation/queue metrics,
  and successful recovery. Both GPUs returned idle and all 81 model files stayed
  hash-identical. The service was stopped.
- Core selected Linux execution/MCP tests passed **97 cases, zero skips**.
  Two Darwin-only selectors were explicitly deselected; this is a bounded Linux
  subset, not the full supported-platform suite.
- Diana's six selected Linux isolation cases passed **6 cases, zero skips**.
  The seventh, real Conda-layout case remains pending. The follow-up used the
  already-prepared Node 24.22.2 after verifying its exact path, owner and hash.
- Diana actual external direct/service comparison passed using a fresh owned
  instance of the same FP8 profile: exactly two model requests, one per path,
  matching independently checked result, zero requests on resume, and drained
  service worker. The process group and listener were removed, GPUs returned
  idle and the 81 original model files remained unchanged. This qualifies the
  external comparison only, not native token capture or all server issue rows.

- Hebe selected standalone Linux isolation passed **4 of the 26 frozen cases,
  zero skips**. Only Core/Hebe are installed; exact ordinary dependency versions,
  canonical archive/RECORD provenance and all input hashes remained verified.
  The other 22 cases retain their separate runtime/integration prerequisites.

- Apollo native CPU preflight passed real RDKit caffeine descriptors and exactly
  300 headless MuJoCo steps, ending at x=0.24999877639003532 m with the episode
  closed. The exact 84-distribution closure and canonical Core/Apollo provenance
  passed before/after. No model call or GPU work occurred in this preflight.

Historical failures are retained. The first FP8 attempt failed before readiness;
the second lacked a positive cancellation witness. CPU preparation first exposed
uv's missing installed archive hash metadata; genuine pinned pip restored exact
wheel provenance without weakening the canonical probe. The first CPU suite
could not locate existing Node in SSH's default PATH; its Core result is carried
explicitly into the separately executed six-case Diana follow-up.


## Evidence anchors

Paths below are relative to the retained `server-s10/20261105-a100-02` evidence
set. Full logs, inventories and raw outputs stay in the local/server evidence
stores; these hashes bind the summarized results.

| Evidence | SHA-256 |
| --- | --- |
| `original-fp8-admission-03/runtime.json` | `394547e60403086706e7e8e7862256d0c4cde715d271386701aac6d703401289` |
| `core-diana-cpu-02/receipt.json` | `6f205d58187c470e9f4b6c60d3620a9bab3edd3968820a12d686864eb33e3e7b` |
| `core-diana-cpu-03/receipt.json` | `8b5ab370dbe0889e87e73e5a7586d42c7588aa6329074e1bf7c482db7b73e205` |
| `diana-original-fp8-direct-service-01/runtime.json` | `573becee7718ed2e3cb1936f8ac08edf4cb0af4c3ea569f7a6213230534236c9` |
| `hebe-cpu-isolation-01/receipt.json` | `6dd6849c70b84f749def232737da046d84e34d29bb1646aafa1ceec95c25e4cf` |
| `apollo-domain-cpu-02/receipt.json` | `b71d0de386804191f8885433099ea3ecd654d84821e0709f8ce103028e6395ec` |

## Remaining gates

Apollo four-domain model flows, Hebe fixed/adaptive model flows, remaining Linux
selectors, applicable integration/native capture, final combination promotion,
normal merges and actual-main validation remain open. Apollo's first native preflight failed in its
evidence serializer (`dataclasses.asdict` on a read-only mapping). A follow-up
guard incorrectly hand-counted the installed closure as 83 instead of 84 and
refused before native execution. The corrected successor derives the exact
inventory from authenticated inputs; its separate native-only attempt passed.
Both failures remain preserved.

The pinned container image is unavailable because Docker Hub/mirror connections
failed. Math also needs proof that its Podman preflight and Docker-context
executor target the same admitted isolated engine. Pi's fixed Linux dependency
closure is prepared; npm downloads are awaiting the owner's separate decision.
No ordinary venv is reported as a Conda-layout pass.

The remaining Hebe namespace lane exposed a portability defect during source
and host-layout inspection: its default library root assumes `/usr/lib64`, while
the supplied Ubuntu host puts libseccomp and Python dependencies in its multiarch
library directory. The product fix and fresh Mac wheel qualification are complete; actual namespace
execution remains pending as described above. The existing four-case result does not qualify that namespace lane or
a subsequent changed wheel.

Apollo/Hebe automatic GHCR CI fallbacks were removed while retaining existing
jobs and tests. Hosted runners still need the approved offline bundle staged.
The last inspected Core/Hebe failed runs had no assigned runner and zero steps;
the underlying cause is unconfirmed. Missing or failed CI runs are not passes.
These results do not close any issue or establish a merged-main acceptance.
