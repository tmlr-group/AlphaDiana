# Issue 139: baseline and affected contracts

> **Historical issue 139 baseline.** This page records decisions before the ownership moves. See the
> [final migration](../migrations/issue-139-final-layout.md) and
> [current validation instructions](../development/validation.md).

This is the S1/S2 working contract for [Diana #139](https://github.com/tmlr-group/AlphaDiana/issues/139). It records decisions before changing owners; it is not a second release register. The [shared coordination register](https://github.com/tmlr-group/AlphaApollo/issues/652#shared-coordination-register) owns cross-repository sequencing. See [the baseline receipt](issue-139-baseline.json) for exact source and check identities.

The starting Diana main is `5f3ff1f55ece2e3dbe7d0118d8781bf63a129f8b`. The isolated branch starts there, with no runtime changes in this documentation slice. Diana declares Python >=3.10; the measured Mac profiles are 3.10.22 and 3.13.18. There is no adopted Diana `DEVELOPMENT.md` or `docs/development/validation.md`; the pinned Core skill is guidance, not adoption of Apollo's repository policy. This work follows Diana's AGENTS/contribution instructions and actual retained commands. The authorized endpoint for the agent is local commits, with coordinated review and delivery by the parent task.

## Compatibility and ownership inventory

| Present owner and consumers | Planned owner / preserved contract | Required check before switching |
| --- | --- | --- |
| `api.py`: `ad.agent`, `ad.dataset`, `ad.runner`, `ad.analyzer`; direct applications | Public facade remains; evaluation orchestration moves to `workflows` | Existing custom component/score/resume and source-independent installed examples |
| Former `engine/runner.py`, `batch_runner.py`, `task_dispatcher.py`, `rollout_campaign.py`, config and component wiring | Canonical `workflows` implementations with exact supported `engine.*` module aliases | Mechanical full-text mapping and 283-case host selection passed; fresh installed ordering, cardinality, scorer validity, checkpoint and stateful-memory checks remain required |
| `dashboard/api.py` version 1; former `dashboard/backend/{service,job_manager,analysis_jobs,data_loader,models,sandbox_manager}.py` | Canonical `evaluation_service` implementations with exact legacy module aliases; public dashboard API remains | Mechanical mapping, aliases and host service/analysis checks passed; fresh installed Core GUI acceptance remains required |
| `command_api.py` version 1; `engine/campaign_api.py` version 1; `engine/single_rollout.py` | Diana operations remain, Core owns parsing/presentation | Core CLI evaluation commands, campaign and single-rollout installed calls |
| `harness/native.py` version 1 | Keep native cleanup/config/tree operations unchanged | Existing public native validation and owned process/container cleanup tests |
| `harness/_internal/training.py` capture records and Pi/DeepSeek producer | Narrow public capture port below, then responsibility-based internal decomposition | Real canonical capture production and wire round trips; no trainer/scorer import |
| `results/{store,artifacts,validity,statistics,lifecycle}.py` and `analysis` | Remain Diana evidence/analysis owners | Valid-score completion, latest attempts, denominators, protected projection, original bytes on rescore |
| `data_preprocess/robotics/snapshots` and `benchmarks/robotics` | Prepared data and benchmark lookup remain distinct | Audit each duplicate producer/consumer/hash before deletion; do not conflate similarly named catalogs |
| `harness/skills`, proxy/bridge scripts, native restriction C source, scorer YAML, action prompts and data snapshots in package data | Remain installed resources of their present owner until a consumer-bound move | Wheel resource reads and copied-worker origins, not source-path-only checks |

Core's current clients import `alphadiana.dashboard.api`, `alphadiana.command_api`, `alphadiana.engine.campaign_api` and `alphadiana.engine.single_rollout`. Their corresponding paths stay callable until installed Core client checks pass. Configuration keys, registry names, tool IDs, result schema identifiers, task IDs and dataset identities are compatibility contracts, not rename targets.

The four original main checkouts remain untouched. Apollo and Hebe are optional. The current approved six-wheel combination remains `626-training-cleanup`, manifest SHA-256 `a67fcf52841dfbb8152ad0b5e12c8624c418275676133bce5c81de7fae812696`. Main heads and historical approved wheel source commits are different identities; neither is substituted for the other.

## Capture producer and consumer decision

The Diana and Hebe owners agreed the following bounded port for the existing Pi/DeepSeek consumer. Implementation is a separate producer slice; this agreement does not mark all S2 or S5 complete.

- Public module: `alphadiana.harness.capture`; `NATIVE_CAPTURE_API_VERSION = 1`.
- Public record: existing `TrainingCapture`, with `from_dict` and `to_dict`. Preserve object identity, validation/error behavior and `alphadiana.native-training.v1`. Importing the version gate must not import runtimes or optional consumers.
- Producer: Pi/DeepSeek `Agent.solve()` via the existing native harness; full record in `AgentResponse.metadata['training_capture']`, consumer projection in `metadata['hebe_training']`. The latter deliberately removes raw `calls` before handoff. Parsing cannot reconstruct those calls; an omitted calls field restores an empty sequence.
- Hebe's selected native `run_episode` imports the public record lazily, parses the existing projected dictionary, and retains its comparison against the actual authorized server/model/publication/plan. `NATIVE_HARNESS_API_VERSION=1` remains a separate cleanup/configuration gate.
- Parsing validates a record; it does not independently authenticate a model, bless a publication, score a response, or authorize protected evidence disclosure. A syntactically valid `policy_attestation='declared'` is not verified serving identity.

| Evidence / schema | Actual producer | Consumer and authority |
| --- | --- | --- |
| `alphadiana.native-training-request.v1`, legacy accepted training config | Hebe native episode's explicit plan and Diana dispatch binding | Diana `capture_config_from_dict`; task/sample/model and algorithm constraints preserved |
| `alphadiana.native-training.v1` | Diana native capture through Pi/DeepSeek; native IDs/logprobs come from the serving response | Public record reader; Hebe native episode checks exact authorized identities before projection |
| `metadata.hebe_training` from `hebe_model` / `hebe_opencode` | Hebe-owned model/checkpoint bridge, with its existing distinct fields and guards | Existing Hebe projection; do not silently impose the stricter Diana-native schema |
| Authoritative evaluation row / `score_status` | Diana scorer and result store after subject execution | Result validity/statistics and Hebe's explicit valid-score selection; raw capture is not a score |
| `alphahebe.training-batch.v2` and retained legacy reader | Hebe batch projection; Diana's existing collector also emits this schema using a caller-supplied scoring callback | Hebe algorithm/group validation; that callback is not automatically Diana's official scorer |
| Provider trace/logprob sidecars | Diana `harness/proxies/native_capture.py` and result persistence | Analysis/observation; text logprobs or reconstructed final-answer tokens are not native training capture |

Preserve round/task/sample/attempt, policy weight/tokenizer/template digests, model identity, token IDs/masks/logprobs, termination/usage, publication/attestation, evidence references and both existing sampling-plan representations. Hebe separately retains independent-group/cardinality/task membership, valid-score/error/timeout and exact-plan checks. Do not export `NativeTrainingCollector`, `TrainingBatch`, a trainer, or an endpoint solely because a white-box test imports it. Hebe's OpenCode `NativeCapture`/`TokenCaptureEndpoint` are not selected for unification until their different semantics are compared.

## Lifecycle decisions before the S6 move

The initial `JobManager` baseline had a per-instance RLock, wrote `.jobs.json` with warning-only failure, and changed reopened active jobs to `interrupted`. Cancellation sets legacy `cancelled` immediately while active work can drain. `TaskDispatcher` stops pending work and waits on its executor. The separately documented repairs below add authority without treating legacy status as termination evidence.

| Boundary | Chosen rule and failure behavior | Implementation status |
| --- | --- | --- |
| Mutation authority | Diana selects one persistent lease path per canonical results directory/run. Acquire the shared Core nonblocking `FileLease` before side effects. Conflicting independent owners refuse; unsupported locking refuses. Do not unlink/recreate a locked file. Directory creation and status semantics remain Diana. | Core provider and live same-run contention regression implemented; no fallback to RLock or status JSON |
| Service metadata | `.jobs.json` spans multiple runs, so its writer needs a service-directory owner distinct from a runner's per-run lease. Read-only inspection uses readers, not another service writer. | Lifetime FileLease and explicit close/drain implemented; competing-process and corrupt-history refusal tested |
| Cancellation | Keep graceful stop-dispatch/drain. Record request, draining, execution ended and known release separately. Legacy `cancelled` readers remain valid, but that word is not proof of worker termination. Report unknown cleanup when evidence is absent. | Additive worker_state separates intent, drain and unknown; no remote termination claim |
| Completion | Valid JSONL rows under the current scorer are the completed-sample authority. Per-task mirrors, reports and live progress are derived. Failure after JSONL commit must not replay that sample. | Existing completion rules preserved; committed-view failure and zero-call valid resume tested |
| Before admission | Required request persistence/ownership failure prevents subject or deployment execution. Do not report a successfully admitted durable job after a failed required write. | Evaluation deployment now runs inside the admitted worker after run authority; write failures, cancellation drain and unknown deployment refusal tested |
| Side effect without committed result | Persist an immutable subject admission before dispatch and attribute its terminal JSONL row. Missing or conflicting attribution refuses replay; no force/retry flag can establish cleanup. | Real child-crash baseline reproduced; typed uncertain-attempt refusal and persistence-failure regression implemented |
| Restart | An active owner blocks duplicate work. A crash-released OS lock says only that the lock is free, not that descendants/resources are gone. Reconcile owned resource evidence, otherwise retain unknown and refuse unsafe replay. | Tracked unknown attempts refuse before setup; completed-row resume remains supported. Native/external cleanup is not inferred |
| Redo | Existing readers do not provide authoritative redo generations. Existing tracked histories refuse in-place redo before setup or deletion; select a distinct new run. | Direct/service baseline compared for failure, changed membership and interruption; both entry points enforce refusal |
| Stateful memory | Keep `task_retries=0` for cross-sample/task memory and refuse partial resumes that cannot reconstruct native state. No general exactly-once, distributed scheduler or power-loss durability claim. | Existing refusals retained |

The file lease is a mechanism supplied by Core, not the entire recovery policy. Do not add a second job/status store or claim the table is already implemented. A concrete failing baseline case and a separate behavioral fix precede any relevant relocation.

## External adapter profile and loader matrix

The selected profile is `external-python-local-endpoint`: a separately built and installed small adapter package using only `Agent`, `AgentResponse`, `AgentRegistry.register` and `ad.agent`/`ad.runner`. Its owning Python application imports it before configuration. No plugin discovery framework is needed.

| Entry point | Loader contract |
| --- | --- |
| Explicit in-process Python application | Import installed adapter, register its key, then compose and execute through the public API |
| In-process evaluation service | Same explicit application bootstrap before creating/submitting to the service; verify selection sees that same registry |
| New interpreter / generic CLI / private worker | Process-local registration is absent unless the declared bootstrap imports the package. Unbootstrapped selection must refuse before execution; the initial profile does not promise arbitrary CLI discovery |
| Native Pi/DeepSeek worker | Existing built-in protocol and frozen worker provenance; not a transport for arbitrary registered Python classes |

Initial real witness: one public arithmetic prompt, one sample, one call, numeric scorer, temperature 0, seed 17 where supported, at most 64 generated tokens, 30-second request timeout, 120-second overall budget, zero retries. Save the actual answer and score (including a wrong answer); then reload/analyze and resume with zero additional model calls. Reject a mismatched/unregistered adapter before calling a model. A deterministic local HTTP fixture separately covers failure/timeout/redaction paths. This proves integration and explicit loading, not model quality or isolation from malicious in-process Python.

The preflight inventory found local `llama-b11960` and Qwen2.5-0.5B-Instruct Q4_K_M (SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`). Rehash the exact executable/model and freeze the adapter wheel, runtime flags, prompt and output before the scheduled run. Availability is not inference evidence. Use a fresh Diana/Core environment with Apollo/Hebe absent, outside checkouts; never inherit the rich baseline environment as the independence witness. No paid service or new downloads are implicit.

The separate affected `pi-harbor-native` lane requires Harbor, Linux-compatible Node/Pi, task image and actual adapter/model execution. The prior [Harbor snapshot/replay oracle](../validation/harbor-snapshot-replay.md) is useful but not Pi-Harbor acceptance. Do not provision a full Terminal-Bench campaign for this small external adapter slice. Mac-hosted Docker remains Linux container execution, not native Darwin isolation.

The separately reviewed [run ownership repair](issue-139-run-ownership.md), [committed-result boundary](issue-139-result-authority.md), [service ownership/admission repair](issue-139-service-ownership.md), [atomic resume replacement](issue-139-resume-admission.md), and [uncertain-attempt/redo boundary](issue-139-attempt-authority.md) close their measured baseline defects. Unknown tracked attempts refuse replay rather than claiming recovery. The subsequent [evaluation service move](issue-139-evaluation-service.md) changes ownership only; the separate [deployment admission repair](issue-139-deployment-admission.md) closes pre-admission dispatch in deploy-and-run/resume and refuses unknown deployment outcomes. The [capture producer slice](../harnesses/native-capture-api.md) is implemented; consumer activation still requires an exact artifact and Hebe anchor.

## Validation sequence and progress

The focused clean-source Python 3.13 baseline passed **87 tests, 0 failures/skips**, with nine endpoint/container/process cases deliberately deselected. It used the existing read-only `diana-package313` dependency environment and asserted the new source worktree origin. The wrapper and recorded installed dependency files were unchanged. This is source baseline evidence, not a new full suite or standalone installed claim.

```bash
# From the exact Diana source revision, with the selected environment's Python.
"$DIANA_TEST_PYTHON" -B -m pytest -q -ra -p no:cacheprovider \
  tests/api/test_composable_api.py tests/api/test_rescore_validity.py \
  tests/harness/test_native_api.py tests/harness/test_deepseek_training.py \
  tests/harness/test_pi_training.py \
  -k 'not endpoint and not routes_real_container and not process_cleanup'
```

The retained corrected full installed Mac suites used Diana runtime/test source `2c42d73e506dcd10337fcf8c4ce90658f27c4720`: **2,118 passed, 76 skipped** on each Python version. They supersede the earlier full-suite failure only for that exact later run; the original failure receipts remain unchanged. Selected Pi/Docker and Harbor checks have separate receipts, not blanket closure of all skips. A changed capture producer needs fresh installed tests and deliberate Hebe anchor/combination coordination.

For later full runs, prepare fresh 3.10/3.13 environments from the exact historical ordinary dependency inventory and new approved candidate wheels. Retain an untouched source archive and a separate test harness whose package path resolves to the installed wheel, including child interpreters. Assert installed identities before/after and keep original environments read-only. The existing task helper `check_diana_matrix.py` demonstrates this staging; its historical constants are not an executable command for a new candidate. Schedule full suites and model/native services with the shared resource wrapper, one heavy/model workload at a time on the 16 GiB Mac.

Use canonical Core `package_combination.py validate` and `export` with a new candidate ID/status and exact wheelhouse before testing changed providers together. Only after applicable reviews/checks does Core record approval and new consumer manifests/bundle; the existing approved-only fetcher does not accept this multi-provider candidate. Retain the old approved bundle for rollback. No GHCR grants/publication, server or GPU work is authorized by this slice.

| Stage | Current status and next exit evidence |
| --- | --- |
| S1 | Active: baseline, selected checks and owner inventory recorded; complete installed/client/resource inventory continues |
| S2 | Capture, run/service ownership and uncertain-attempt refusal contracts tested; final installed external-adapter and consumer qualification remain required |
| S3 | Core FileLease consumer and real-process contention tests implemented; other shared mechanisms remain inventoried |
| S4 | [Catalog authority audit](issue-139-catalog-authority.md) and canonical runtime reads implemented; generated legacy views retain exact bytes and full task projections. Installed resource qualification remains required |
| S5 | Narrow public capture producer, [native configuration/invocation/evidence ownership](issue-139-native-ownership.md), and [capture/transport/batch decomposition](issue-139-capture-ownership.md) implemented and tested; fresh installed producer/consumer and selected runtime qualification remain pending |
| S6 | Run/service ownership, durable admission, atomic replacement and attempt/result authority repairs tested; evaluation service and [workflows](issue-139-workflow-ownership.md) mechanically relocated, deployment dispatch placed under its owned worker. Installed client qualification remains open; uncertain recovery stays explicitly refused |
| S7 | [Frozen historical result cases](issue-139-result-compatibility.md), rescore/persistence and analysis checks passed; final installed combination remains required |
| S8 | Canonical ownership/navigation and approved offline foundation pins updated; real offline installer contracts passed. Final installed package/resource/client and example acceptance remain required |
| S9 | Pending complete applicable Mac matrix and real selected profiles |
| S10 | Pending S9 and separately authorized applicable server acceptance |

No stage is marked complete, no issue is closed, and the current Mac readiness claim is limited to the checks actually recorded.
