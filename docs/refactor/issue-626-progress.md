# Issue 626 execution evidence

> **Historical issue 626 progress record.** See the [current documentation index](../README.md) for package and
> runtime guidance.

This chronological log covers AlphaDiana's part of the four-repository refactor.
Initial commands used an isolated Python 3.12 environment; later entries identify
the separate Python/platform profiles and shared heavy/light check slots. Full logs,
dependency freezes, source identities, and command results are retained in the
workspace's `.refactor/evidence/diana/`; they are not published because they
contain machine-specific paths.

## P0: merged-source baseline

Baseline source: `64e1ff754ed98e3319ec4bf6c29b2d96bcf7753c`, clean checkout.
Installed extras: `analysis,evox-native,dashboard`; test tools: `pytest,build`.
`uv pip check` passed. The resolved dependency freeze is
`baseline-requirements.txt` in the private evidence directory.

| Check | Result | Evidence directory |
| --- | --- | --- |
| Full tests inside the coding tool sandbox | 1054 passed, 83 failed, 81 skipped, 7 errors | `20261103T154542882255Z-baseline-pytest` |
| Same full tests with host process permissions | 1139 passed, 5 failed, 81 skipped | `20261103T154816023038Z-baseline-pytest-host` |

The first run could not bind local fixture servers, query process state, create
the temporary home-directory canaries, or launch nested macOS Seatbelt tests.
The host run removed those environmental failures without changing source or
weakening the candidate sandbox.

The five remaining failures asserted the fixed context-window headroom removed
by accepted product commit `48153fcd41536aebde3bbeba7d8d23497a8d0987`.
The tests now retain positive-integer validation and Pi-only configuration
boundaries, while accepting positive windows without a fixed output reservation
precheck. Product behavior is unchanged.

Focused regression: `python -m pytest -q tests/harness/test_native_harnesses.py
tests/harness/test_pi_context_window.py` passed 54 tests, with one installed-Pi
check skipped (`20261103T155313919634Z-p0-pi-contracts`).

Skipped checks remain unverified: Linux-specific sandboxing, pinned container
images, installed native Pi, optional Torch/NetworkX, and Node-dependent tests
when Node was absent from the baseline PATH. Subsequent stage evidence records
any expanded coverage separately; a skip never means that capability passed.

## P1: Core artifact hashing consumer

Harbor artifact provenance now calls `alphacore.hashing.file_sha256`; the duplicate
implementation was removed. Artifact paths, byte counts, digest values, and
access labels are unchanged. The dependency is bounded to `>=0.1.0,<0.2` and the
validated source is Core commit `61f1bd6b6fa7895cfbc755b42f01c84c0abf85f0`.
The installed frozen wheel SHA-256 is
`ea6b6a9ff3332d8804ced1373afc70f6cc4850db2c5844f33b1738c58bb1dcdf`.

The Core consumer and existing Harbor regression tests passed; evidence is
`20261103T160259538117Z-p1-core-harbor`. Dependencies are supplied from the
four-repository wheelhouse; no unpublished remote package is assumed available.

## P2: process identities and the macOS capability gate

New leases record a schema, PID, and process creation time. Linux can still read
its old start-tick leases. Cleanup validates all lease shapes before signaling,
rejects reused PIDs, and rechecks same-user marker ownership before killing an
individual detached process. Invocation markers keep normal completion from
terminating a sibling solve sharing the same execution ID.

The initial Darwin experiment passed 27 tests but failed both orphaned-system-
process recovery cases (`20261103T155601978936Z-p2-darwin-native-process`). A
separate canary confirmed that macOS returns an empty environment for its
protected `/bin/sleep`, even while the parent is alive. PID creation identity
alone cannot discover a detached orphan. No polling heuristic was substituted.

Consequently, `runtime=process` now fails before launch on macOS with an explicit
capability error. Linux recovery assertions remain intact and require a Linux
run. A separately validated container profile remains necessary for the complete
Pi/DeepSeek cleanup and protected-input gates.

Frozen macOS verification passed 22 tests; 17 Linux/runtime checks were skipped
and remain unverified (`20261103T160839259038Z-p2-frozen-portable-ownership`,
`content_unchanged=true`). This proves portable identity checks, scoped Python
descendant cleanup, and the platform rejection; it does not complete P2.

## P3: prepared data and versioned AIME scoring

The prepared-data SDK, AIME and custom builders, manifests, and private pairing
now live in `alphadiana.data_preprocess`. Existing serialized versions and storage
defaults are unchanged. The public reader verifies only public file digests,
rejects unexpected fields and escaped paths, and works without private files.
The top-level package now loads public API names lazily so importing the SDK
does not import evaluation registries or runtime implementations.

`aime_prepared` and `integer_answer` retain Apollo's ID, integer-gold, extraction,
and unscoreable-verdict rules. Existing `aime` and `numeric` recipes retain their
different ID and tolerance rules. AIME agent projections now omit gold and
private metadata while retaining execution identity. `ScoreResult` explicitly
admits the `None` verdict already supported by persisted unscored records.

Frozen protocol, SDK, public-boundary, saved scoring replay, denominator,
deduplication, resume, and existing API regressions passed 118 tests
(`20261103T161136641765Z-p3-aime-protocol-and-sdk`). The installed Core is commit
`060c09c8547b6430feb87a2a1acc8ff16a828f3e`, wheel SHA-256
`6b7826e8ef7c5fee2af9c1c21bf2aee8594d9c8bcddaee5fd83ad2e2346907aa`.
The real Apollo adapter, cross-system runs, and protected filesystem canaries
remain separate acceptance work; this data/scoring slice does not complete P3.

## P5 measurement ownership and external native supervision

The reference-free measurement implementation and its seven provider test files
moved from Hebe to `alphadiana.measurement`. Only Hebe's observation/improver
projection remains in Hebe. Wire schema identifiers, sandbox labels, calibration
rules, invalid-result handling, and coverage denominators are unchanged. The
private direct worker's module path and packaged Pi extension now resolve in
Diana. Shared immutable mappings use the frozen Core `04438e2` wheel.

EvoX scorer configuration now optionally accepts a supervisor-owned `control_root`
and passes it to the existing public `NativePythonRunner`. A supervising worker
can invoke the existing `cleanup_native_processes` after scorer termination;
registry paths remain absent from runtime identity. Existing creation-identity,
Seatbelt, detached-candidate, and owner-SIGKILL tests are retained.

Validation: `p5-measurement-contracts-host` passed 122 tests with 2 existing
optional-science skips; source content was unchanged. Its first restricted run
passed 116 and failed six loopback server binds with EPERM; the host rerun used
the same source, not weaker assertions. Full runtime/container/Pi checks remain
pending. A previously queued P3 full suite was cancelled before acquiring the
resource lock; it executed no tests and provides no pass evidence. P3's frozen
wheel built successfully and imported its public SDK in a clean wheel-only
installation without Apollo or Hebe present.

## P3 real Apollo execution adapter

The optional `apollo` agent now delegates to Apollo's frozen public execution API
version 1. It passes task ID and problem only, rejects unsupported attachments
and foreign sandbox injection, and records canonical workflow/agent evidence.
Unknown usage stays absent. Failures retain their exception and partial evidence;
cancellation traverses the actual Workflow cleanup. This in-process integration
rejects strict filesystem isolation and does not claim a protected holdout runtime.

The dedicated integration environment uses frozen Apollo `045f5dbc`, Core
`04438e2`, and installed package ownership checks. Apollo's transitional wheel
still bundles legacy Hebe, so this environment contains no standalone Hebe and
is not evidence for final namespace acceptance. Diana's base environment remains
without Apollo; discovery imports the adapter without importing that dependency.

`p3-adapter-and-protocols-final` passed 69 tests with unchanged source, including
three constructed AIME outputs (correct, wrong, and unscoreable), saved-result
rescoring without model contact, repeated task IDs, timeout and cancellation,
public-input sentinel checks, and optional-import checks. The real bounded
Apollo calculator computed 21 + 34 = 55 across two model turns and one tool call;
the tool ID/result survived Diana normalized-trace persistence. Only generation
was replaced with a constructed model; execution, tools, persistence, scoring,
and replay used their real implementations. These are integration/contract checks,
not live-model quality or OS-level protected-file isolation evidence.

The clean `b69d4af6` full host suite with Node 24 ran 1,407 checks: 1,332 passed,
74 skipped, and one failed because the new Darwin process capability refusal
preceded an existing invalid Pi `bash_timeout` diagnostic. Configuration checks
now precede the platform gate; the nine existing relevant assertions pass. The
Darwin refusal and isolation assertions remain unchanged. This full run covered
measurement loopback/direct-worker behavior and actual macOS native isolation;
optional Pi/container/science and Linux-specific skips remain explicit gates.
The dedicated `-I` wheel-only Apollo/Diana integration also passed all six checks
using the frozen `b69d4af6` Diana wheel without source-import overrides.

## P7 first data-family batch

Diana now owns CSV parsing; BrowseComp/BrowseComp-ZH/GAIA/xbench-ds preparation;
DeepResearch-Bench/DeepResearchGym/DeepConsult preparation; and public MathTask,
ALE-Bench, AlgoTune, and HorizonMath catalog/qualification data. The implementations
retain source revisions, manifests, private-field exclusions, official catalog
order, archive validation, and `grader_not_integrated` states. Online verifiers
and solver recipe composition remain Apollo-owned. Robotics and Bio preparation
require further shared-contract and formal-evaluator migration and are not
claimed complete in this batch.

The migrated data suite passed 151 tests with two existing optional upstream /
network skips (`p7-catalog-public-projection`). Eight original provider-only Math
checks were relocated from the mixed online-verifier suites together with their
constructed fixtures. An additional import probe passed for all new data modules
without loading Apollo, Hebe, Diana engine/scorers/harnesses, datasets, or Arrow.
Apollo compatibility callers are coordinated separately; provider success alone
is not acceptance of the combined installation.

## P6 shared owned-process mechanisms

Native program execution now consumes Core `4d81c4d` for private control-directory
validation, durable process records, creation-identity checks, and owned-process
cleanup. Diana retains its existing exception type and process record schema.
Native runtime identity includes the actual executing Core component identity;
Hebe's worker identity and trusted wheel pin must therefore be refreshed together.

`p6-core-owned-process` passed 114 tests with three existing optional-science /
platform skips on the host, with unchanged source. These include the existing
native candidate cleanup and EvoX checks; no isolation assertions were removed.
Separately, root's `p2-linux-native-exec-tmpfs` exercised frozen Diana `8c1afeda`
in a real Linux ARM64 container: 31 passed and eight skipped (one Darwin-only,
seven requiring live Pi). The first container run's five failures came from
Docker's default non-executable temporary mount; changing that mount to
`rw,exec,nosuid` preserved both product code and assertions. This provides Linux
process recovery evidence, not a live Pi or protected-filesystem canary guarantee.

## P7 Bio preparation and formal answer policies

Diana now owns Bio task packages, evidence capture, drug/gene preparation,
PerturbHD reconstruction/freeze/evaluator-image orchestration, protected ranking
metrics, validation budgets, and test-once ledgers. Historical artifact schemas,
image labels, metric bytes, grading recipe values, and public/private boundaries
are preserved. Evaluator images stage Diana's actual canonical modules. The
owned split-runner revision was recalculated from the relocated code bundle.
Public STATE mappings and all eight mapping resources belong to Diana; generic
model bindings and explicit expected-seed/checkpoint receipt checks use frozen
Core `fdecab0`. The gene recipe retains its existing seed 42 and binding identity.

Formal exact, environment-success, and mathematical grading now have Diana
ownership and explicit protocol identities. Apollo online voting and self-check
policies remain distinct. Core still owns only shared marker/format mechanisms.
The legacy percent, unit, fraction, unordered-answer, and tolerance rules are
pinned by parity tests; unsupported environment grading is refused before offline
execution, and missing answers/timeouts retain unscoreable verdicts.

The original Bio baseline passed 233 tests with four optional skips; the original
formal math baseline passed 96. The complete migrated Bio/formal/AIME slice passed
383 tests with three external-asset/container skips after installing CPU AnnData
and scikit-learn dependencies. Training-only calibration and gene projections
actually executed. Public contract import probes do not import engine, harness,
or metric execution. The first relocation check found test package-name collisions;
explicit test package identities fixed collection without changing assertions.

A separate owned temporary-file probe confirmed inherited unrestricted SymPy
`parse_expr` could execute Python supplied as answer text. The file was removed.
This checkpoint records ownership and parity only: it is not a releasable symbolic
evaluator until the following dedicated parser restriction and regression slice
closes that confirmed issue. A plain subprocess timeout is not filesystem isolation.
### P7 guarded symbolic protocol

The inherited symbolic fallback evaluated answer text through SymPy's Python
parser. An owned temporary-file canary confirmed that this could execute Python
before the migration. The separate security fix constructs expressions directly
from a mathematical AST and publishes `apollo.math_expression.v2`. Numeric
literals, symbols, arithmetic, known mathematical functions, numeric constructors,
and unknown symbolic functions remain supported. Attributes, subscripts, string
arguments, comprehensions, lambdas, keyword arguments, and private names return
an unscoreable verdict. No `eval` or `parse_expr` executes answer text.

The existing independent subprocess timeout remains in place; it is a resource
limit, not filesystem isolation. All 162 formal/AIME checks passed, including
the historical valid-math corpus, expanded function/LaTeX parity, constructor and
keyword escape attempts, an owned file-write canary that remained absent, and a
real timeout from a non-main thread. Evidence label: `p7-symbolic-v2-security`.

### P7 robotics data and protocol ownership

Diana now owns the CALVIN, LIBERO, LIBERO-Pro, RoboCasa, RoboDojo, and VLABench
preparation modules, published catalog snapshots, and CPU-only formal task
protocols. Generic robot schemas and source lookup come from Core. Scene
execution and policy adaptation remain Apollo consumers. Existing schema names,
catalog digests, task ordering, horizons, panel seeds, and source pins are
preserved. Core's explicit source-root environment selects external checkouts;
Diana supplies its own checkout-relative fallback for source discovery.

The original Apollo provider baseline was 76 passed and one missing official
CALVIN checkout skip. The moved provider suite initially passed 85 tests with
the same skip, including ten existing RoboDojo panel/Memory protocol checks.
The mixed CALVIN planner test stays with Apollo; Diana tests its data preparation
without importing inference code. Simulator execution and unavailable official
assets are not claimed as validated by these CPU protocol tests.

### P7 general prepared answer evaluation

The `prepared` benchmark now joins verified prepared public/private rows while
preserving task UIDs and keeping gold, grader selection, source bindings, and
other private metadata out of solver tasks. Its `prepared_answer` scorer uses
the dataset's explicit formal protocol and persists that identity with every
verdict. Existing `numeric`, `exact_match`, and `math_verify` scorers retain their
separate meanings. Replay rejects a recorded protocol that differs from the
installed policy instead of silently changing the score definition.

All 169 prepared/formal/AIME tests passed. The new integration cases build actual
prepared bundles, score integer/exact/symbolic answers, replay saved results
without a solver, and reject `environment_success` before agent setup. This text
adapter intentionally requires an environment-specific integration for physical
success predicates. Public-input projection remains distinct from filesystem
isolation.

### P7 remaining benchmark provider ownership

HLE-Verified loading and protected hybrid scoring, ALE-Bench task/scoring rules,
SkyDiscover/EvoX Problems loading and evaluation, its Podman lifecycle adapter,
and Circle Packing's independent geometry scorer now belong to Diana. Hebe
retains search feedback, source submission, observation, and promotion adapters.
The original pinned external dependency revisions and evaluator names remain
unchanged. Solver projections retain only the public statement, images, and
execution identifiers, excluding gold and private evaluator metadata.

Circle Packing consumes Core `7aad3456661958c9dce30fa1429a1339c8b1a1c6`
container execution and canonical JSON. The existing `hebe` container ownership
label and schema remain explicit protocol settings so cleanup and runtime
identity continue to match existing submissions. No scorer trusts candidate
reported sums or executable serialization.

The clean Hebe provider baseline passed 109 tests with three unavailable ALE
package skips. Diana's canonical provider/prepared suite passed 118 tests with
the same three skips; shared discovery/public-boundary tests passed 116 checks,
and all 14 Circle Packing checks passed against the frozen Core wheel. Core's
own separately recorded live Docker acceptance covers resource and owned cleanup
mechanisms; the Diana scorer tests use constructed evaluator data and do not
claim official ALE assets or live SkyDiscover scientific evaluation.

### P8 public command operations

The public command API now owns config loading, validation, Terminal-Bench
preflight, ROCK service ownership gates, unconditional runner teardown, batch
validation, saved reports, and environment diagnostics. Single-rollout execution
and campaign materialization moved out of parser modules. Measurement file
operations now accept explicit paths, source labels, and credentials. The lazy
Bio facade exposes existing scientific operations and evidence-file persistence.
The historical parsers currently consume these providers pending the separate
Core CLI presentation cut. Public EvoX checkout/digest aliases are available to
Hebe preparation consumers without private helper imports.

The prior command baseline passed 142 tests. The extracted provider/legacy
command suite passed 150 tests, including invalid-config refusal before setup,
service ownership failures, runner setup/run cleanup, batch atomic validation,
secret-free proxy diagnostics, and campaign file behavior. An additional 49 Bio
facade and command tests passed. The first new campaign test used an unsupported
fixture backend; correcting it to the existing `alphadiana` backend preserved
provider behavior. One attempted Bio test command had a misspelled test path and
collected nothing; the corrected explicit paths passed. No model or external
scientific workload was executed by these command tests.

### P8 evaluation presentation forwarding

The main command group, campaign, single-rollout, measurement, and Bio CLI
presentation now lives in the independent Core CLI app. Diana's historical
entry modules forward to that app and retain the same public provider functions.
The `cli` extra installs the interaction dependency; default README and ROCK
setup commands request it explicitly. Diana's base library no longer depends on
Click. The source-level integrated forward regression passed 185 tests with the
exact Core presentation source `956973b5e4a4ea92ee4499ec5d5510b57e946528`.
Core's 14 focused tests additionally verify that help imports no optional backend.
Installed-wheel acceptance and the remaining data-builder/analysis parser cuts
are separate pending gates; this slice does not claim all P8 work is complete.

### P8 prepared-data command presentation

All thirteen AIME/custom/search/research and robotics preparation/catalog parsers
now live in Core. Diana exposes a versioned allowlisted builder catalog, keeps
formal defaults and suite choices authoritative, and owns catalog verification
and writes through public `build_catalog` operations. Existing `python -m` paths
are compatibility forwards. The provider/source regression passed 177 tests with
two unchanged external fixture skips; every builder help path plus Core's
backend-free top-level presentation checks passed 29 tests. These checks include
actual custom prepared dataset generation and tampered RoboCasa catalog refusal.

### P8 analysis and benchmark operator commands

Offline action/behavior/trajectory report operations now expose a lazy public
provider API, while Core owns their parsers and stdout presentation. EvoX catalog
and math pack/evaluation operator parsers also moved. The previous Math recipe
migration command preserves its explicit status 2. All remaining parsers under
Diana are runtime worker protocols, harness deployment helpers, or bundled skills.

The math pack retains its independent `python -m math_task.evaluate` protocol:
it exports a small fixed worker and the same evaluator implementation. All 33
math optimization checks passed, including real geometry and an actual exported
subprocess with every Alpha package import forbidden. Analysis/catalog/compatibility
regression passed 122 tests; Core's final focused presentation suite passed 21.
The first run exposed an uninstalled GUI app and the former source-only catalog
CLI test's assumption that parser and provider shared a file. After installing
the frozen GUI wheel, the updated test exercises the actual Core CLI with Diana
blocked for help and packaging blocked for execution; its original diagnostic
assertion and the separate legacy source-path execution test remain in place.

The installed domain-only probe also caught an eager single-rollout Runner import:
HTTPX attempted to load its optional Click support before any execution. Runner
loading now occurs only when `run_single` executes. The canonical and historical
Python adapters import without the Core UI packages or Click, and all 49 command
and single-rollout regression checks passed after this narrow correction.

The installed Core CLI end-to-end probe built a protected prepared dataset and
ran the real Diana runner through the command facade. The deterministic subject
received neither the answer nor the private sentinel; integer scoring, protocol
identity, and the complete trajectory persisted correctly. The first full host
suite passed 2,075 tests with 83 explicit optional/platform skips, and found one
compatibility failure: the new command facade bypassed the existing public
`alphadiana.analyzer` factory. Keeping that lazy public seam restored all 18
analysis-command and command-provider tests. A mistyped focused test path in the
first retry collected nothing; the corrected command passed. The complete final
regression is tracked separately in the shared acceptance evidence.

### P3 real local model acceptance and observed native corrections

The final P8 source regression passed 2,076 tests with 83 explicitly recorded
optional/platform skips. The installed Apollo/Core/Diana adapter suite passed
all six cases. Real local acceptance then used the checksum-verified cached
Qwen3 4B model, three fixed AIME source IDs (60, 61, 62), one attempt per system,
and no evaluation retries. Apollo, DirectLLM, Pi, and DeepSeek all exercised their
actual adapters; Pi and DeepSeek ran inside independently owned Linux amd64
containers under Docker Desktop emulation, with only public task input copied
inside. Native Darwin process mode remains refused.

All twelve original outcomes remain in evidence, including wrong answers, token
limit truncation, unscoreable responses, and two DeepSeek protocol failures.
These small bounded runs are wiring evidence, not a system ranking. Actual
Apollo Python tool execution produced stdout `55`, exit status 0, and a confirmed
container-removal receipt after the model requested `print(sum(range(1,11)))`.
Only this exact authorized program could receive a TaskControl approval. The
model server and all six native task containers were confirmed stopped/removed.
A final acceptance-script stdout serializer failed after durable evidence and
cleanup; the report-printer correction does not rerun or replace any attempt.

The observed DeepSeek SDK event reported 85 uncached input tokens, 1,134 cached
input tokens, and 147 output tokens, totaling 1,366. The bridge now includes cache
reads/writes in prompt totals and retains their individual counts. Protocol
failures retain the already observed bridge payload, usage, and trajectory via
the existing partial-response path, with credential redaction and no fabricated
answer or score. All 47 focused native/bridge/persistence checks passed, including
the captured usage shape and a failed partial response through ResultStore.

The corrected installed runtime was then exercised with two separate public
eight-token diagnostics, without repeating the AIME tasks. Both failed responses
retained their partial text, full events, and consistent prompt/output/total
counts; a host-private canary was unreadable inside each actual task container.
This evidence identified the remaining protocol mismatch: the pinned SDK names
its output cap `max-tokens`. The bridge now maps exactly that known value to
canonical `length` and preserves `native_finish_reason` in the raw envelope.
Other unknown or error reasons still fail. All 49 focused checks passed; the
original AIME failures remain unchanged historical evidence.

### Final installed CPU matrix and external opt-ins

The frozen `2d41e330` runtime was tested independently on Python 3.10.22 and
3.13.18. Each full run passed 2,091 cases with 76 explicit skips and found the
same test-only assumption about an installed Dashboard package root. The
corrected test retains actual HTTP/persistence assertions and passed on both
versions; the original failed full commands remain in evidence. All seven
missing-dependency skip events from the previous 3.12 run were closed, enabling
twelve cases. Actual Mac Pi CLI checks additionally passed four cases, and both
exported math tasks passed real Docker build, verification, snapshot replay,
candidate-failure, and checked image-cleanup paths. Runtime package bytes and
the existing wheel remain unchanged. The complete dependency differences, skip
classification, exact evidence references, and limitations are recorded in
[the installed Python matrix](../validation/issue-626-python-matrix.md).

### Final v2 installed combination and Dashboard acceptance

The current frozen combination is Core `5017f632`, Apollo `708854d7`, CLI
`6597211f`, GUI `678b8894`, Diana `2d41e330` and Hebe `e727c2f1`. It passed all
51 independent-installation/order/identity/consumer commands in 18.731 seconds.
Six isolated base environments and both installation orders passed; each order
also passed all six Diana Apollo-adapter cases, for twelve executions with zero
skips. Hebe's exact Diana trust anchor and actual shared-hash consumers passed.
These constructed-provider adapter checks do not change the live AIME outcomes.

The first v2 attempt stopped when the inherited execution sandbox refused the
localhost HTTP fixture after commands 0–35 had passed. Its evidence is retained
in `final-six-wheel-audit-v2`; the unchanged host-permitted retry uses new
environments and is sealed in `final-six-wheel-audit-v2-host/`. The historical
v1 combination (Core `f05c1dea`, Apollo `e7ed1d85`) and its 51-command, 16.47-second
result remain separately recorded in `final-six-wheel-audit/`.

The current installed evaluation Dashboard passed create/export/restart/reopen
and narrow-browser checks in 20.933 seconds with Core `5017f632`, Diana `2d41e330`
and GUI `678b8894`. Input report digests remained unchanged; owned services exited,
and the release owner inspected the saved screenshots. Evidence is
`gui-final/20261103T223751566421Z-v2-installed-dashboard-browser-restart` and
`gui-final/installed-final-dashboard-v2/{report.json,browser/}`. The earlier
10.705-second v1 Dashboard result remains historical evidence.

After only Core was reinstalled in the idle Hebe wheel environment, dependency
and identity checks passed and the protected Diana evaluation/promotion and
real-interpreter probe passed two cases with zero skips in 8.65 seconds. Apollo
and Torch remained absent. Evidence is
`hebe/20261103T224020777297Z-v2-installed-protected-promotion` and
`hebe-protected-v2/`.

These paths are relative to the shared workspace `.refactor/evidence/`. The
[final phase audit](../validation/issue-626-final-phase-audit.md) records full
runtime revisions and qualifications. Diana's runtime and package metadata remain
at the byte content of `2d41e330`; documentation-only delivery commits do not
advance Hebe's trusted source pin. The original Python matrix failures, native
platform gates and scientific M3 limits remain unchanged.
