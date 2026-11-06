# Diana issues 139/141: A800 acceptance

## Final Diana acceptance — 2026-11-06

The owner requested completing the acceptance record and closing Diana issues
139 and 141 after the GRPO execution finished. This section is the current
closure record; the checkpoints below retain their original versions and status.

The accepted platform is A800 (`gpu002`, ordinary host), with the separately
authorized ordinary A100 host and GPUs 0/1 for CUDA training. Mac checks are
excluded. Local CI supplies the acceptance evidence; hosted CI remains separately
reported. Runtime consistency uses owned inputs, public contracts and behavior.
Model loading, sampling and ordinary inspection perform no full-weight hashing.

### Published versions and verification scopes

| Component | Exact source / integration | Scope |
| --- | --- | --- |
| Diana | Runtime wheel `b4bb38f1a13f5d70e1b0c4cd1c89b84527de21a2`; main integration `7b4e60f0d67626807445a51293ca38ff86d6fefc`, PR 144 | Main's runtime package matches the tested wheel; later test/documentation commits preserve its product bytes |
| Hebe consumer | Wheel source `13cc26b801f4a75f50eb788a3f3821c22c89cfb3`; main `39dc5420de9823a355d40e0e148eb53c8f525ca1`, PR 75 | Actual main tree matches the combined CPU-tested source; Diana pin and trusted anchor select b4bb38f |
| Core / optional Apollo | `5669e39dbd8e484996d9a86846a626b4546a171b` / `7991833dc90ac688d67c6575f30d557d069af00c` | Independently installed immutable task providers; no Core/Apollo main integration is inferred |
| Core CLI/GUI | `52d7288081beff0e84cfab0d33f7854c323b3ddd` | Existing application wheels; their actual test scopes remain separate |
| A100 GRPO | Runtime `233b23c4fcfc7c2a7a7c2549dc91afc115f6b316`; published completion record `3b4daee53eb0a6a87b14a1e545de9f519d25ad69` | Separate training profile, with its recorded Core 0d6430b / Diana 3bf52eb providers; not relabeled as a GPU run of the CPU combination above |

### Requirement, owner, public entry and result

Evidence paths below are relative to `/data/xuan/diana-a800-runs` on A800.
The training report links its exact A100 evidence paths. Raw protected captures,
credentials and model files remain outside GitHub.

| Requirement / owner | Public entry and evidence | Accepted observation |
| --- | --- | --- |
| S1–S8 architecture and compatibility / Diana and Core | Canonical-only PR 143, coordinated Core PR 14; PR 144; workflows, evaluation_service, results, analysis and capture | Canonical ownership delivered; supported JSON/wire histories retained; retired Python paths remain removed |
| Independent actual evaluation / workflows and evaluation_service | `check_installed_subject.py`, `post-audit-live-01` | Installed external non-Apollo adapter, Apollo/Hebe absent; direct and service each make one real Qwen request, score correctly, persist/read and resume without another call |
| Evidence and analysis / Analyzer and Artifacts | `post-audit-live-01/{direct,service}/analysis` | SVG/JSON exports, unchanged original results, zero additional model/network calls and weight reads |
| Lifecycle, single writer and protection / evaluation_service | `post-audit-cancel-01`, its fresh-recovery receipt and cleanup check; full contract regressions | Actual active HTTP child drains; early close/competing writer/unsafe resume refused; fresh recovery succeeds; controlled fault cases retain their distinct outcomes |
| Linux isolation / native_program | `post-audit-linux7-01/linux7-{310,313}.xml` | Seven actual namespace/seccomp/science/Node/Conda cases per Python; zero failures, errors or skips |
| Ordinary native observation / PiAgent | `post-audit-native-01` | Two actual calls, 56 tokens, exact token/logprob alignment and real nonce feedback; observer closed, no retained native lease |
| Training capture and consumer / public capture API and Hebe projection | `capture-handoff-03`; `hebe-main-integration-01/logs/capture-consumer-replay.json` | Original two-call, 57-token capture has owned publication and actual tool observation; current consumer reproduces the one-sample/two-turn batch, rejects malformed records, and performs no new model call or weight read |
| Optional installed agent / ApolloAgent | `post-audit-apollo-01` | One actual Qwen call, answer 55, authoritative score and unchanged durable rescore |
| CPU regression and installation / provider owners | Audit matrix and `hebe-main-integration-01` | Diana 2456 passed / 57 skips per Python; Core 937 / 17 per Python; combined Hebe 3043 / 277 on 3.10 and 3045 / 275 on 3.13; two fresh six-wheel installation/provenance gates and pip checks passed |
| Containers and applications / Core plus consumers | Existing rootless Docker/Pi/math records; measurement 36; CLI/GUI records; final CLI history 23 | Required scoped resource/lifecycle checks executed; application contracts passed; no browser-rendering or unselected simulator campaign is inferred |
| Actual main verification / Diana and Hebe | PRs 144 and 75; `main-delivery.json` | Main integrations verified against tested trees; Diana 36 and Hebe 11 post-merge cases passed without skips; merged invalid branches cleaned |
| Downstream CUDA handoff / Hebe | Published A100 training and numerical reports linked below | Tiny SFT/GRPO and 27B SFT passed; original-budget 27B GRPO executed both rounds, passed numerical gates, exported/reloaded and cleaned owned resources |

The full Diana matrices retain their candidate-06 Core provider. The final Core
delta only moves workspace staging/backup; Core full suites and affected Apollo
consumers were rerun. Final installed Linux, standalone, native and analysis
paths use Core 5669e39 / Diana b4bb38f. Source suites, installed selections,
historical captures and CUDA profiles keep their actual scope; counts overlap.
All skips retain their recorded external-runtime, asset or platform disposition.

### Completed GRPO execution and downstream learning status

The published [A100 training report](https://github.com/tmlr-group/AlphaHebe/blob/3b4daee53eb0a6a87b14a1e545de9f519d25ad69/docs/validation/refactor/a100-training.md)
and [final installed-wheel result](https://github.com/tmlr-group/AlphaHebe/blob/3b4daee53eb0a6a87b14a1e545de9f519d25ad69/docs/validation/refactor/a100-grpo-numerics.md#final-installed-wheel-result)
record both original-budget rounds. Maximum likelihood errors are
0.000014692545 and 0.000015422702, below the unchanged 0.05 threshold. All original
trajectories remain; exact-match rescoring and independent advantage checks agree.
The candidate changes 496 merged target weights; 578 non-target weights match
the base. Fresh FP32 candidate/baseline loads have finite logits. The run and
reload fit the 1650/1800-second limits; 22 recorded process identities are absent
and both GPUs return to 1 MiB and zero utilization.

**Hebe's learning qualification remains failed:** round two has zero within-group
reward variance, zero advantages and zero gradient. Its optimizer-state weight
changes do not establish a second effective learning round. This outcome remains
tracked under [Hebe issue 72](https://github.com/tmlr-group/AlphaHebe/issues/72),
with failed attempts and original trajectories preserved. No reroll, score change
or weakened numerical threshold is used for this closure.

### Closure disposition

The owner's current closure instruction accepts the Diana architecture,
evaluation, isolation, evidence and producer/consumer handoff delivered here.
Hebe owns learning algorithms and their effectiveness gate. Broader Apollo
simulator/provider campaigns remain under [Apollo issue 655](https://github.com/tmlr-group/AlphaApollo/issues/655);
optional Codex/native training-stack variants retain their scope under Hebe 72.
Local Codex namespace/syntax/behavior checks passed 14 cases, with one explicit
installation-layout skip. Deferred variants are retained as such, rather than
marked executed. This closes the accepted Diana scope and leaves the independent
Apollo/Hebe acceptance issues under their owners.

## Historical execution checkpoints

## Scope and candidate

The owner authorized A800 (`gpu002`, confirmed not to be DAAI) as the acceptance
platform, replacing the historical two-A100 requirement. No Mac execution or Mac
completion gate is required. Canonical ownership, public contracts and behavior
checks establish consistency; no new content-fingerprint system is introduced.
Existing artifact-distribution and protected-provider trust checks remain separate.
The owner's subsequent instruction accepts local CI as the CI gate. Hosted
GitHub Actions availability and account billing are not completion requirements.

The canonical-only migration was already delivered. This candidate preserves it
and does not restore retired imports. Its production changes are:

- Ignore absent absolute `.pth` directories when assembling native Python software
  roots, retaining the existing rejection of arbitrary source-directory grants.
- Let the bounded endpoint recipe use the explicitly configured loopback port,
  retaining model/admission matching, protected task projection and no-retry limits.
- Remove recursive package scans and report hashes from that recipe. Record
  installed versions/origins, output paths and actual behavior instead.
- Correct a legacy test that hard-coded Core 0.1.0 to check the installed
  distribution version, preserving its public-owner and wire-field assertions.

| Repository | Source used |
| --- | --- |
| Diana | `788f5dc858fba2c97ad41bed15dfb6cf195b59ea` plus this task's isolated diff |
| Core | `0d6430b581ecb0b17ffd13b3bb0dca02110320c7` |
| Apollo | `ca99ab9c58775f90b2f96c33c109231675474bbf` |
| Hebe | `e7ce44650811f818ef2b1a058d6d55840f76a539` plus the capture-loading candidate |

Core/Apollo source remains unchanged. Hebe now has a scoped owned-publication
loading repair described in its A800 capture report. The original research
checkouts and running dashboard are unchanged. The task checkout is
`/data/xuan/diana-a800-acceptance`; environments, wheels, commands and raw evidence
are in `/data/xuan/diana-a800-runs`. The original Diana wheel remains in `wheels`;
the candidate is `wheels-repaired/alphadiana-0.2.0-py3-none-any.whl`. It is a local
candidate, not a newly approved or published release.

## Observed validation

Counts below overlap and must not be added into a combined test total. The full
source runs retain their original skip counts; separate supplementary passes do
not relabel those runs.

| Check / evidence under the evidence root | Actual result |
| --- | --- |
| `baseline-recipe.xml`, `baseline-pth.xml` | Reproduced old-port refusal, recursive provider scan and absent `.pth` failure before repair |
| `recipe310.xml` | 15 passed |
| `source310-final.xml` | Full source matrix: 2451 passed, 57 explicit skips, zero errors/failures |
| `source313-01.xml` | Full source matrix: 2451 passed, 57 explicit skips, zero errors/failures |
| `installed310-02.xml`, `installed313.xml` | Each installed workflow/service/native selection: 214 passed, zero skips/errors/failures |
| `linux7-310-repaired.xml`, `linux7-313.xml` | Each real Linux isolation selection: seven passed, including genuine Conda layout; no skips/errors/failures |
| `endpoint-actual-final/receipt.json` | Actual installed standalone direct/service: one intended Qwen call per route, correct official scores, matching analysis counts, zero extra calls on resume |
| `external-installed-01/{direct,service}/summary.json` | Actual out-of-tree subject wheel, explicit cold bootstrap: one call per route, zero resume calls, correct saved/analyzed results; Apollo/Hebe absent |
| `live-cancel-02/summary.json` | Actual HTTP child active at cancellation; early close and competing writer refused; worker drained; cancelled-job resume refused without generation |
| `live-cancel-02/fresh-recovery/receipt.json` | Fresh service recovery: one real call, correct committed result and zero resume calls |
| `pi-observation-01/summary.json` | Actual Pi 0.85.1: two requests, 58 generated tokens; fresh file nonce absent from first request and present in next tool observation; exact token-ID/logprob alignment |
| `apollo-actual-02/summary.json` | Actual installed Diana-to-Apollo text workflow: one Qwen call, answer 55, official integer score, durable read and unchanged rescore; no tool claim |
| `apollo-adapter-baseline.xml` | Seven installed optional-adapter contracts passed |
| `hebe-capture-contracts.xml` | 18 installed public capture/native contracts passed using labeled constructed records |
| `podman/native310-01.xml`, `podman/native313-01.xml` | Each actual Pi/DeepSeek container and lifecycle selection: 25 passed, zero skips |
| `podman/math310-01.xml`, `podman/replay310-01.xml` | Two real math-container scoring/replay cases and one verifier restoration case passed |
| `rootless-docker/core-native-live.xml` | Existing strict Core container test passed: real CPU/memory/PID limits, offline/read-only policy, timeout, overflow, OOM and cleanup; Core checks unchanged |
| `capture-handoff-03/summary.json` | Installed actual owned Qwen/Pi → Diana capture → Hebe SFT batch: two calls, 57 generated tokens, real nonce observation, exact ID/logprob alignment, verified owned publication, one sample/two turns, zero controller weight reads/hashes |
| `hebe-full310-02.xml`, `hebe-full313.xml` | Complete Hebe checks with its approved baseline Diana wheel: 2945 passed/271 explicit skips on 3.10; 2947 passed/269 skips on 3.13; no failures |
| `numeric-fixed-01/report.json` | Actual standalone Core/Hebe + Pi/Qwen fixed numeric job: six trials, nine measurements, 20 requests, objective 14 → 10, x=2, no extra generation on duplicate/read/reconcile |

| `core-apps310-final.xml` | All 187 installed CLI/GUI application cases passed |
| `consumers313.xml` | All 212 Core application plus Apollo/Hebe contract cases passed |
| `core-boundaries310.xml` | 119 process/lease/generation cases passed; one Darwin-only kqueue case skipped under A800 scope |
| `install-entrypoints310.xml` | All 13 existing offline installer contracts passed, including the 11 skipped in the full source run |

The full matrices use system CPython 3.10.12 and Conda CPython 3.13.18. Both opt
into real Linux namespaces, explicit Node and the locked Pi 0.85.1 executable.
Installed selections import from site-packages. Independent endpoint profiles
use their separate CPython 3.10.20 environment, containing Diana/Core, the chosen
external adapter and ordinary dependencies only.

The shared endpoint was `http://127.0.0.1:18957/v1`, served ID
`qwen3.8-27b-fp8`, FP8 snapshot `017b9c7af6b5689d5dd426a76e0bc077eb5ca20a`,
vLLM fingerprint `vllm-0.21.0-56d591c3`. Existing serving processes were never
reconfigured, restarted or stopped. Requests were bounded and serial within each
profile. The Pi observation used a frozen non-thinking/512-token policy and the
existing capture SSE projection; it is not a training-v1 policy publication or a
strict filesystem-isolation claim. Cancellation proves evaluator drain, not
immediate model-engine abort. Application tests do not claim browser rendering.

Dependency checks passed in all five final profile environments. Changed Python
files pass Ruff and the complete diff passes whitespace checks. The full static
check reports 132 findings in 48 untouched files, none in changed files. The two
native-program files already fail formatter checks in the original baseline;
unrelated whole-file formatting is excluded.

## Failure handling and remaining requirements

Original failed attempts and raw logs remain under the evidence root:

- Downloaded portable CPython builds lacked getrandom support. Strict device
  mounts on bubblewrap 0.6.1 prevented their fallback; system/Conda interpreters
  resolved admission without changing isolation. A manual build lacking SSL
  development dependencies was not selected.
- The first cancellation harness incorrectly expected cancelled-job resume;
  the actual public refusal was retained, and a fresh recovery was tested.
- The initial Apollo calculator profile failed preflight before generation. A
  text-only profile avoids unnecessary file grants and validates the adapter.
- Core application tests initially needed importlib mode for same-named modules.
  The host's pre-existing `/tmp/.git` then correctly blocked Hebe materialization;
  a new task-owned `/var/tmp` directory resolved that setup issue without deleting
  the marker or weakening destination protection.

Current remaining gates:

1. **Actual CUDA parameter updates:** the capture/consumer handoff above is now
   complete. It is separate from actual BF16/SFT/GRPO optimizer training. The
   owner subsequently allocated A100 GPUs 0/1 and requested coordination with
   Codex thread `01a1aedd-65ba-72c3-9d5f-e1d63e9ed357` on host
   `remote-ssh-discovered:A100_40G_1`. No A100 execution is claimed here.
2. **Remaining original external runtimes/assets:** deferred Codex, simulator and
   training-stack rows retain their own prerequisites and evidence. Completed
   container and numeric rows above no longer depend on administrator work.
3. **Candidate delivery and consumer admission:** the owner supplied the Git
   author and authorized pushing task branches for A100 checkout/testing. The
   full Hebe runs use its approved baseline Diana bytes; the actual capture uses
   the task's repaired Diana candidate. A new approved multi-provider combination
   and required upstream trust-pin publication are distinct from these passes.
   No pin, merge protection, main branch or issue-closure gate was bypassed.

The original container permission gap is resolved by actual kernel proof. The
user service now has CPUWeight=100 and AllowedCPUs=0-63, exposing cpu/cpuset;
rootless Podman is 3.4.4. Its Docker compatibility API adds writable /run and
/var/tmp mounts, so the Core experiment correctly refused it. That compatibility
experiment was withdrawn. The unchanged strict Core test passed using a task-only
native rootless Docker 29.1.3 user service; that service was then stopped.

Native model loading and sampling do not read or hash all weights. The owned
publication reuses the existing cache's published blob identities and one
checkpoint object drives loading, sampling, capture and consumer projection.
A controller audit hook rejects any .safetensors open; the inference engine alone
reads weights to load the actual model. No file-stat verification cache was
retained. The explicit artifact audit remains separate from runtime admission.

The two issues are not declared complete while the remaining gates above are
unpassed. Raw failed attempts retain their own logs and output directories.

Historical hosted-CI diagnostics remain in `diana-ci-annotations.json` and
`core-ci-annotations.json`: Diana run `42021204766` and Core run `42021197299`
did not start because of account billing/spending restrictions. Under the owner's
local-CI instruction, these diagnostics do not block acceptance and require no
account or workflow change.

The audits below describe the earlier goal state. The owner subsequently cleared
that goal and accepted local CI; they do not reinstate hosted CI as a gate.

Follow-up audit: the preceding goal turn made implementation and validation
progress. The next turn re-read both issues (their source requirements were
unchanged), confirmed the staged candidate and absence of remaining task
processes, and verified the actual A800 container preconditions above. The
publication, account and administrator inputs remain unresolved. No live job is
being waited on, and the goal remains incomplete.

Third consecutive blocking audit: staged changes and evidence remain intact;
Git author name/email are still unset, no publication record has been supplied,
and A800 still delegates only memory/pids. There are no running task processes
or remaining independent authorized lanes that can satisfy the outstanding
gates. Further completion requires the requested owner/administrator inputs;
the goal meets the blocked threshold rather than the completion criteria.

## Current audit repair and real-flow checkpoint — 2026-11-06

The historical blocked audits above are superseded by the owner's later
authorization, administrator configuration and completed tests. Main integration
and issue closure are not authorized by the task-branch publication request.

The current tested runtime combination uses Core `5669e39`, Diana `b4bb38f`,
Hebe `e02cd3b` and Apollo `7991833`. Diana `9011f48` adds only a regression test;
later documentation commits leave the selected package bytes unchanged.
The task-owned candidate-07 manifest and rollback archives remain preserved.

Core now owns safe archive admission, staged restoration and rollback without
requiring workspace-parent write access. It retains disk snapshots without an
unbounded archive cache and avoids rereading newly published artifact bytes.
Diana owns admitted candidate copies, independent analysis views and the actual
worker resources executed by native/measurement instances. Repeated runtime
directory hashes and whole-distribution scans are removed. Historical PerturbHD
receipts retain their old identity; new receipts use its explicit v2 profile.

Latest runtime verification under the existing evidence root:

| Requirement / public owner | Actual entry and evidence | Observed result |
| --- | --- | --- |
| Independent subject evaluation / workflows and evaluation_service | `check_installed_subject.py`, `post-audit-live-01` | New environment with Core/Diana and the installed external subject only; one real Qwen call per direct/service route, correct official score, matching counts, zero extra calls on resume |
| Analysis and original results / Analyzer and Artifacts | `post-audit-live-01/{direct,service}/analysis` | SVG and JSON export; original result bytes unchanged; analysis made zero model/network calls and no weight reads |
| Native invocation and observation / PiAgent | `check_pi_observation_final.py`, `post-audit-native-01` | Two real requests, 56 generated tokens, fresh nonce enters the next tool observation, exact token-ID/logprob alignment, observer closed and no retained native lease |
| Cancellation, drain and single writer / evaluation_service | `check_live_cancel_final.py`, `post-audit-cancel-01` | Actual HTTP child active at cancellation; early release and competing owner refused; worker drained, cancelled resume refused, one actual request and no replay |
| Fresh recovery / evaluation_service | `post-audit-cancel-01/fresh-recovery` | One real request, correct saved/analyzed result, no additional resume call |
| Installed Linux isolation / native_program | `post-audit-linux7-01/linux7-{310,313}.xml` | Each seven required cases passed with zero skips/errors/failures, explicit Node and genuine Conda layout; Apollo/Hebe absent |
| Optional agent consumer / ApolloAgent | `check_apollo_actual_final.py`, `post-audit-apollo-01` | Independently installed Core/Diana/Apollo, Hebe absent; one real request returned 55, authoritative score passed, saved result rescored unchanged |
| CUDA training / optional Hebe consumer | Published `codex/diana-a100-validation` at `903be41` and its A100 validation report | Actual tiny SFT/GRPO and 27B SFT passed. Two-round 27B GRPO remains incomplete while its owner investigates actor/rollout precision |

The new runs use the existing shared Qwen FP8 snapshot
`017b9c7af6b5689d5dd426a76e0bc077eb5ca20a` and vLLM 0.21.0 at the explicitly
selected endpoint. Seven real requests were made across the five bounded profiles.
No shared service was configured, started or stopped. The ordinary Pi observation
is not a new training-policy publication, and cancellation proves evaluator drain
rather than model-engine abortion. Original failed setup/validation attempts are
retained; their corrections introduced no additional model requests.

Full CPU matrices remain separately scoped: final Core passed 937 cases each;
Diana passed 2456 each and Hebe 3031/3033 with the preceding Core provider. The
last Core delta affects workspace restore only; its full provider and actual
Apollo consumers were rerun. The latest installed Linux and real-flow checks
above use the final Core/Diana wheels. See candidate-07's qualification record
for exact source identities, skip reasons and inherited scopes.

The original Goal is still active. Complete the A100 numerical repair and both
required GRPO rounds, publish the verified repair, reconcile the final provider
combination and its affected real paths, then perform the remaining authorized
delivery steps. No partial numerical check substitutes for actual training.
