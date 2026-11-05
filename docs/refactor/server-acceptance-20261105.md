# Linux acceptance progress — 2026-11-05

This checkpoint records the approved original-FP8 inference scope. BF16 conversion
and all SFT/GRPO training are deferred by the owner and have not passed. The six
refactor/server issues remain open; final integration and actual-main checks are
pending. This documentation update preserves the frozen runtime test baseline.

## Current follow-up results

The active work remains T3/T6 (Linux contracts and defect repair). T4 is partial:
Diana direct/service and Apollo Bio/Robotics passed their selected original-FP8
flows. Robotics passed its corrected stopping profile in a separate preserved
attempt; its earlier failure remains recorded below. T7 normal
integration and T8 acceptance/closure have not started. These results do not
qualify all Linux rows or actual main.

## Actual native Pi capture milestone

Diana's preserved `native-gpu-actual01` run passed the bounded original-FP8
native-capture profile: **two real generation requests, 40 completion tokens**,
one real tool call returning `5`, and final answer `5`. The live serving instance
reported `CachedQwen2Tokenizer` with the exact snapshot template and
`processed_logprobs`; native token alignment and model identity checks passed.
Policy attestation is **declared**, not published-policy or training acceptance.

Canonical installed Core/Diana provenance and the complete dependency inventory
were identical before/after. Both full snapshot checks verified **81 files,
30,890,049,597 bytes** against the frozen hashes. Owned native processes, leases
and listeners closed; the model process group was absent, its port was free and
both approved GPUs returned idle. Historical failed attempts remain preserved.

This result does **not** prove issue #141's fresh-nonce observation requirement:
the arithmetic answer `5` is insufficient evidence of an unpredictable tool
observation. A separate bounded two-call follow-up is planned. Actual Hebe parser
handoff, ordinary non-capture Pi execution and Diana evaluation through the
installed Apollo public adapter also remain separate acceptance rows.

All training and Codex-specific work remain owner-deferred. Container execution
still lacks CPU-controller delegation; Hebe's proposed 32,768-token context
profile awaits a decision. Hosted CI and offline runner artifact staging remain
unresolved. No full Linux acceptance, final main merge or issue closure is claimed.

Evidence paths below are relative to `server-s10/20261105-a100-02`.

| Evidence | SHA-256 |
| --- | --- |
| `diana-native-pi-profile/native-gpu-actual01/runtime.json` | `e9e9f72e9d9f1f1a7579da60a5c71b3e6856e910a68a1d038849546b66f01cfd` |
| `diana-native-pi-profile/native-gpu-actual01/native/receipt.json` | `cf9cf49243d2c73bfe63f18d23c96c263603c6b2ddfd03e62747fcea98fc7e87` |

## Successor76 affected Linux CPU qualification

The offline combination with manifest SHA-256
`76e39721f2240abf5bae64319d29627004d756bc1349d792a6df0338e95f5df6`
now passed **105 distinct affected Linux CPU contracts: Diana 26 and Apollo 79**,
with zero failures, errors or skips. The actual XML case sets match the unchanged
Mac-qualified selection. This supersedes the earlier pending successor CPU gate;
it does not promote the combination to full Linux acceptance.

Diana completed its 26 cases in CPU03 with exactly 56 installed distributions
(the approved ordinary 54 plus Core/Diana). **The global CPU03 receipt remains
failed**: the subsequent Apollo test collection omitted its required GUI artifact.
The separate Diana component receipt binds that failed global record, the passing
26-case XML, and both canonical/inventory records. Its result is carried without
rerunning the tests or changing the global failure status.

Apollo then passed the unchanged 79 cases in CPU04 with exactly 76 distributions:
its existing approved ordinary 73 plus Core/Apollo/GUI. The GUI workbench uses the
standard-library HTTP transport; no additional third-party dependency was needed.
Canonical wheel provenance, installed member hashes and complete inventories were
identical before/after both completed suites. All 20 commands belonging to these
two completed components passed without timeout; no owned child remained.

Earlier transfer, fixture, input-path, receipt-serialization and dependency
preparation failures remain preserved. Byte-copy transport reconstructed the two
new wheels to their approved whole-file SHA-256 values; it did not build new
artifacts. No old environment, product source, lock or acceptance criterion was
changed. These constructed CPU contracts do not establish actual model, GPU,
container, native-producer or training acceptance, and no issue is closed.

Evidence paths are relative to the retained `server-s10/20261105-a100-02` set.

| Evidence | SHA-256 |
| --- | --- |
| `successor76-cpu-03/receipt.json` (global failure retained) | `84832e04b8375b448cf7f303cc9001d8c22d284c7e499565e15b328faa2d366b` |
| `diana-successor76-component.json` (Diana 26 passed) | `975557466e54db5fc4a93038c8e5ecdbd810848e7b9e41b5f59aae68f96869a2` |
| `successor76-cpu-03/alphadiana.xml` | `25d88a9d21eee78d2eac5ce1ff9dbcd1346aad9f4146f40e0b0ddd74878d3270` |
| `successor76-cpu-04/receipt.json` (Apollo 79 passed) | `cfcfcc700615a762bbaf28044c3297ec92dba21447dffd51e853f64a7bf1c478` |
| `successor76-cpu-04/alphaapollo.xml` | `833053de47c7884d35ddf93de4aa6f801f37fa10730f32c8b7c903ca071387b3` |
| `successor76-cpu-final-audit.json` | `5cbef06432996fe4a012f52a186e8d0fbb6258ad97cb13db8c88264dd39fabdf` |

## Pi runtime, failed numeric attempt and container blockers

The exact locked Pi SDK passed real Linux offline installation in an owned user
and network namespace, followed by genuine Node import and runtime validation.
All 14,097 runtime inventory entries were bound to the receipt. The remaining
original Pi Linux canary then passed unchanged: the deliberately invalid preload
was rejected before candidate import or any model request. No test was skipped;
canonical providers, dependencies and SDK files remained unchanged.

Hebe's original 26-case ledger is **16 passed and ten Codex owner-deferred**.
This completes the currently active subset of that isolation checklist, not the
separate fixed/adaptive numeric or native-capture model acceptance.

The first actual fixed numeric profile failed after one request. Its configured
1024-token output limit became `max_completion_tokens: 1` on the genuine Pi wire;
the service returned one generated token and `finish_reason: length`. The pinned
SDK reserves 4096 context tokens. A pure SDK calculation from the recorded initial
request estimates 5161 input tokens and reproduces the clamp at an 8192 context.
A proposed separate 32768-context profile restores the initial 1024-token cap in
that calculation, but requires the owner's budget decision and new real execution;
it is not a full-history fit or optimizer pass. No SDK source, output oracle,
request limit or product dependency was modified. The failed attempt is retained.
Owned service/process cleanup passed, both GPUs returned idle, installed providers
stayed unchanged, and both full checks verified all 81 original model files.

The fixed Node image and Python 3.12.11 image bytes are downloaded and digest
verified. Actual container startup remains blocked: the user's delegated cgroup
exposes memory and pids, but no CPU controller, so required `--cpus=1` fails before
container execution. No limit was dropped and no host/admin setting was changed.
The owner has been asked to arrange CPU-controller delegation or explicitly defer
that scope. A separate Docker 29.6 metadata query against an owned Podman 3.4.4
Unix API passed in a positively verified task-only store; it does not prove
container create/start or isolation behavior.

An earlier image load incorrectly relied on a storage environment setting that
this rootless Podman did not apply to its effective graph/run roots. Inspection
found the image in the user's default store. The failed owned container was
removed, but the image is retained because prior image absence in that exact
store was not conclusively recorded; no broad cleanup or unrelated deletion was
performed. Subsequent operations use explicit paths and verify effective storage
before mutation. This placement limitation remains documented, not hidden by the
successful metadata-only check.

| Evidence | SHA-256 |
| --- | --- |
| Actual Pi runtime receipt | `4eae8a2a3d13a8417ab39a9da91597de01b7a45eebd329dcf4099d28c139a888` |
| Original Pi Linux canary receipt | `b7df01777a769bf52eb18afdf2ad9573e474c093d2b90a22013fa48f541f834e` |
| Failed fixed numeric runtime | `e813426c437e6c1cbcf391d72c6643857555390039ace12bd1cdd9c41932abd8` |
| Pure SDK context-budget calculation | `0221538805c0a0c3d5b45858e7d7bd9daf4a9f070ee62624cef1029221e8053c` |
| Failed container runtime receipt | `4c81614caa072d875082452dcf1c9b2c0f8484ee3b39d9c5a569c618080e06a8` |
| Verified task-store API metadata receipt | `4656a6812cc62f1f37654718160aa96c525d1c3aaf9580d33488427952318c3d` |

## Conda execution and owner-deferred Codex scope

The owner has deferred all Codex-specific Linux tests. No Codex CLI or
code-mode-host binary is admitted or downloaded for this round. The ten Codex
rows in Hebe's original checklist remain deferred, not passed. BF16 conversion
and SFT/GRPO training remain separately deferred; no issue is closed.

The actual fixed Miniforge 25.3.1-0 runtime, Python 3.12.11 and hash-verified
NumPy 2.2.6 passed the two unchanged Linux Conda-layout canaries: one Diana and
one Hebe test, with zero failures, errors or skips. The 56/57-distribution
controller environments and canonical first-party identities stayed unchanged.
All 26,535 original runtime members were preserved during preparation; all
27,507 resulting entries were identical before and after the canaries. All
15 recorded commands passed and no owned child remained.

At the Conda checkpoint, Hebe's original ledger was **15 passed, 10 Codex
owner-deferred, and one Pi case pending**; the later Pi result above supersedes it. These counts exclude separate capture-consumer,
model-flow and numeric-optimization suites. Pi installation is now complete. Actual container
execution, native producer capture and full original-FP8 integration remain
open; new successor wheels still require their own Linux installed checks.

| Evidence | SHA-256 |
| --- | --- |
| Conda installation receipt | `909786fa4b091283291c94c21433ae001ea1065317a9c911d261dc2281fbba3b` |
| Conda science preparation receipt | `1daf96c03b8b1c950f18553661174855b25e69928a49134c55237f9f59f93df3` |
| Two original Conda canaries receipt | `a3b0c822e5f9e32be44617ce542b2c3bac28c85217321f9db465482d90bda8ac` |
| `conda-canaries-actual-audit.json` | `61aa9afff2f72a475394bb7c95ba2ffb0a3783338224a36798119865109d262a` |

## Corrected Robotics and successor artifact checkpoint

Robotics prompt commit `4cf8ce12c1e225c18cfea44add084d17d91e3fab` explains how to
read the existing tool response and stop on the caller's task-goal observation.
Its strict raw-JSON parser, independent numeric oracle, four-request limit,
three-action/300-step limit and 256-token per-response limit remain unchanged.
The actual corrected Linux original-FP8 run passed three requests: two tool actions
executed 200 total steps, then the model returned the measured
`x=0.24987515015643164 m`. The server recorded three natural completions and 97
generated tokens; no extra request or fabricated final answer was supplied.
Owned cleanup passed, both GPUs returned idle, all 81 snapshot files and installed
providers remained unchanged. This uses the prior qualified Apollo wheel and
frozen recipe, not the newly built Math artifact.

The earlier invocation-only attempt 03 mistakenly used system Python. It failed
before GPU sampling, service launch or model requests. Its receipt is preserved;
attempt 04 requires the exact admitted isolated Python interpreter before starting.
The original model-behavior failure from attempt 02 is also preserved.

Two narrow source fixes now have new offline artifacts:

- Apollo `325c635f3cefa0abef4d3012f4c576d8d4c34464` binds Math preflight and
  execution to the same explicitly selected local Unix container endpoint,
  preserving default-context behavior and approval revalidation. Actual Linux
  Docker-client/Podman-API compatibility remains unqualified.
- Diana `703de03475bdfe42f99b9eeb66b91d87bc90c65a` adds opt-in token-ID-labelled
  logprob capture with exact positional ID coverage and finite-value validation.
  Original responses and mandatory model/policy identity checks remain unchanged.
  Actual producer identity, native harness and processed sampling probabilities
  require a separately qualified live profile; this source fix alone is not a
  native-capture or training pass.

Successor manifest
`76e39721f2240abf5bae64319d29627004d756bc1349d792a6df0338e95f5df6`
contains Apollo wheel
`fbac859faa41d414e6ad78294277e297d65ce7416d1952df9245bda54fedefec`
and Diana wheel
`a5f9836344b7fafadc363f6b1d5ded4a731802f92a043455edba5f4dc55f7359`.
Core, CLI, GUI and Hebe rows are unchanged from the namespace candidate below.
Fresh offline installed Mac Python 3.10 and 3.13 environments each passed 79
Apollo and 26 Diana affected tests, with zero failures/errors/skips. Canonical
six-wheel records, dependencies and inputs remained unchanged. This is affected
surface qualification, not a repeated full historical suite or Linux acceptance.

| New evidence | SHA-256 |
| --- | --- |
| `apollo-original-fp8-robotics-03/runtime.json` (prelaunch refusal) | `55dbcbbac9270ede3a8add8d0389540ed0d4be3a68f1ed1fbd25969312e91b73` |
| `apollo-original-fp8-robotics-04/runtime.json` | `40cc0e63eb4e04227b14d03922fd789f345921ecc501a7db8e7fcc8fe31a4224` |
| `apollo-robotics04-actual-independent-audit.json` | `9a4f4e8d50351fac31fc54315ccf24778d436bc35b08eeff5ee9dba1cf944c8c` |
| `successor-mac-installed-qualification.json` | `e20117c9b558f8655cfb71528bf63df9d659c0978d0dd81b01d122c3b269c950` |

## Prior namespace candidate and other completed subsets

The prior Hebe candidate manifest is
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
- Installed GUI application/client checks passed four cases with zero skips in
  a fresh 61-distribution Core/Diana/GUI environment. The three frozen HTTP
  contracts and exact packaged frontend resources passed via TestClient;
  all seven frontend resource hashes matched the approved GUI wheel. This is
  application/resource integration, not browser rendering or JavaScript execution.
- Diana actual original-FP8 service cancellation/drain passed with exactly two
  model requests. Cancelling the service job while its active HTTP reader was held
  stopped subsequent dispatch within that job; a short close timed out and retained
  the result lease until
  the active worker drained. A replacement service then completed an independently
  scored recovery request. Both the active and recovery results scored correctly.
  Attempted-dispatch and successful-request ledgers matched exactly. This profile
  demonstrates public service drain semantics, not immediate model-engine abort:
  both provider requests completed naturally, and server abort count was zero.
  Owned process/listener cleanup passed, both GPUs returned idle, providers stayed
  unchanged, and all 81 original model files passed the final hash check.
- A separate Core/Diana/new-Hebe environment passed two original Hebe-owned
  science/private-authority and ignored-constructor tests using the actual Diana
  NativePythonRunner. These do not qualify the Hebe namespace adapter.
- Hebe's 30 unchanged capture reader/projection contracts passed on Linux with
  zero skips, reusing the already verified 57-distribution Core/Diana/new-Hebe
  environment without installation or downloads. Canonical provider identity,
  exact dependencies, input hashes and owned cleanup passed before/after.
  These constructed-input cases are separate from the 26-case Linux isolation
  checklist; they do not qualify actual native capture, model flows or training.
- New-Hebe standalone Linux checks passed the original four cases with exact
  Core/Hebe-only installation. The subsequent namespace attempt passed all eight
  original cases with zero failures/errors/skips, including actual host-file,
  network/process and runtime-write denial, source/service composition, resource
  limits and owner-death cleanup. It reused the verified 56-distribution
  environment without reinstalling and explicitly carried the earlier four-case
  receipt; those four were not counted as newly executed.
- Across the standalone four, namespace eight and separately integrated science
  two, **14 distinct cases from the original 26-case Hebe checklist passed at that checkpoint**.
  The later Conda and Pi results bring the current total to 16; ten Codex
  cases are owner-deferred.
  Canonical installed archive/RECORD provenance, exact dependency inventories,
  runtime/library fingerprints and input hashes passed before/after. Every
  command and owned cleanup in the successful namespace run passed; its copied Python prefix
  and all 705 runtime files were verified. No model or GPU work occurred in these
  CPU lanes.
- Both failed namespace preparations remain preserved. Attempt 01 refused an
  external `sitecustomize.py` alias before copying. Attempt 02 copied the runtime
  but refused intermediate directories created as `0775` under the host umask.
  The successful attempt 03 omits only root-level host startup hooks disabled by
  the product's existing `-I -S` invocation and creates every new directory with
  explicit `0755` permissions inside its private root. Other escaping aliases
  and unsafe permissions remain forbidden. These assembly corrections changed
  neither product code, wheel, selectors nor assertions. Both failed receipts
  and the attempt 02 runtime tree are retained separately.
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
| `gui-client-cpu-01/receipt.json` | `37bfce7f5c8607bde8c10241dbef922e919b10f352e3ed33172e55aa2640e6aa` |
| `diana-original-fp8-service-cancel-01/runtime.json` | `a05a53d861c4f310027c8783f3d4bf96df09ad28be4b5c89c246eb6b54bb053d` |
| `diana-original-fp8-service-cancel-01/evaluation/receipt.json` | `038ebf89657014bc01670ed675bafd17620ce21306059af12a672097e61ae930` |
| `hebe-capture-consumer-01/receipt.json` | `4acc1217e5b9600087408e0dec3469c24e8169b8290022f88c824147155fdf8c` |
| `hebe-diana-science-01/receipt.json` | `3eba7e3264e2660bb7793ee3216b5f46a0df702a3dc6090b15a3372977e27c95` |
| `hebe-namespace-linux-01/receipt.json` | `42a4694b614052a36f142b964442fdea67b05f9217e44dff1af26e4d7026ca35` |
| `hebe-namespace-linux-02/receipt.json` (failed assembly) | `6272ac1b1f953733fbd6334db2b1b78ed3f9811af978f4d92a68b69b654b6821` |
| `hebe-namespace-linux-03/receipt.json` | `fc804d834a6aa45b4d8167f069d92ca23571a93db8acac46179802dc8ba16ec3` |
| `hebe-namespace-linux-03/hebe-namespace-eight.xml` | `60a53aad23adeac34089737391c62384166a9888722eace88acedef1e8963e0a` |
| `hebe-namespace-linux-03/runtime-inventory.json` | `9d7840db7ef635f29add47e3d7c88d5c02ccab59369f89fc9058515c969981ac` |
| `apollo-original-fp8-bio-robotics-02/runtime.json` (failed campaign) | `f8ae26cbf48f3273363890117462d58c23665adaa06e55258250e751d6dd50d1` |
| `apollo-original-fp8-bio-robotics-02/bio/report.json` (passed subset) | `3ec524bf1d81b7470d37d6d545682086144abc4f0da7e98fcd9311b80b34ec5f` |
| `apollo-original-fp8-bio-robotics-02/robotics/report.json` (failed subset) | `2a8c92b1c2f73a1df3d856d412c7d3fd72452af0182f9a8d2b2ece2d2f811ced` |

Remaining native/provider rows, actual container execution and hosted CI
remain separate open work. No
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

- The earlier Hebe wheel's selected standalone Linux isolation passed **4 of the 26 frozen cases,
  zero skips**. Only Core/Hebe are installed; exact ordinary dependency versions,
  canonical archive/RECORD provenance and all input hashes remained verified.
  That historical receipt remains unchanged; the current wheel's 14 distinct
  passing cases and remaining 12 are recorded in the follow-up above.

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

The owner has now authorized existing-lock npm/pnpm downloads with integrity
verification, fixed-digest container images and fixed-version hash-verified Conda
runtime downloads into task-owned directories. Provisioning is in progress;
authorization and network availability are not execution passes. Docker Hub and
its earlier mirror failed; an accessible official image source is being checked
against the unchanged digest. Math's source-level endpoint mismatch is repaired,
but actual isolated engine/image compatibility remains required. Codex-specific Linux
tests and their binary downloads are now owner-deferred. Actual Conda-layout
execution passed as recorded above; ordinary venvs are not substituted.

The Hebe namespace lane exposed a portability defect during source
and host-layout inspection: its default library root assumes `/usr/lib64`, while
the supplied Ubuntu host puts libseccomp and Python dependencies in its multiarch
library directory. The product fix, fresh Mac wheel qualification and actual
eight-case Linux namespace execution are now complete at the candidate identity
above. This resolves that bounded portability gate; it does not qualify the
remaining model-flow gates or the owner-deferred Codex rows.

Apollo/Hebe automatic GHCR CI fallbacks were removed while retaining existing
jobs and tests. Hosted runners still need the approved offline bundle staged.
The progress-06-head audit found 23 Core/Hebe jobs with no returned execution
steps and unavailable representative logs; the connector does not expose enough
runner or annotation data to determine the cause. Apollo had no returned PR run
for its head or synthetic merge despite a declared PR trigger. Diana's exact
head declares only a manual/main-push artifact-verification workflow, with no PR
test workflow. Offline bundle staging on hosted runners is also unestablished.
These are separate gaps, not proof of a source-test failure or billing cause.
The audit is retained as `ci-progress07-audit.json`; later documentation commits
need their own current-head CI observation. Missing or failed runs are not passes.
These results do not close any issue or establish a merged-main acceptance.

The progress-08 Core run audit (`ci-progress08-runner-audit.json`) records 17 jobs
with empty steps and `runner_id: 0`. Returned check summaries are empty; annotations
are not exposed through the available connector path. The cause remains unknown,
and the annotation text has been requested. No CI bypass or normal merge occurred.
