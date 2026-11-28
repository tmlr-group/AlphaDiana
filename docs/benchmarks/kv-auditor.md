# Auditor integration

The optional Auditor runs after the Runner scores the
original candidate. It then starts independent native Pi sessions that propose
probes. Diana executes each probe against the trusted reference and the candidate.
A model-authored mutant is validated with the pinned upstream validator. Confirmed
evidence goes to the existing solver, and every new version is scored and audited
again. Formal is a separate workstream and is not included.

```mermaid
flowchart LR
    S[Existing solver] --> O[Original selected tests]
    O --> A[Independent Auditor session]
    A --> P[Model probe + finding]
    P --> V[Reference / candidate execution]
    V -->|insufficient or no finding| E[Persist scoped outcome]
    V -->|actual candidate failure| M[Model-authored mutant]
    M --> T[Pinned upstream regression validator]
    T -->|confirmed| R[Existing solver repairs candidate]
    R --> N[New version + original re-evaluation]
    N --> G[Retained regression]
    G --> A
    T -->|invalid or insufficient| E
```

## Owners in the 0.2 layout

| Concern | Owner |
| --- | --- |
| Evidence types and decisions | `alphadiana/audit/evidence.py` |
| Upstream KV test/validator protocol | `alphadiana/audit/kvstore.py` (over `harness.environments.base.SandboxSession`) |
| Disposable verifier containers | `alphadiana/audit/verification.py` (over `harness.environments.podman.PodmanSandbox`) |
| Audit → feedback → repair → re-audit loop | `alphadiana/audit/stage.py` (fresh agents from `harness.registry`) |
| Budgets and supported combinations | `alphadiana/audit/config.py` |
| Frozen task loading and private-input projection | `alphadiana/benchmarks/skysynth_kvstore/benchmark.py` |
| Original selected-test score | `alphadiana/benchmarks/skysynth_kvstore/scorer.py` |
| Runner invocation, resume filter and outcome gate | `alphadiana/workflows/runner.py` |
| `audit` configuration block | `alphadiana/workflows/config/experiment_config.py` and `validator.py` |
| Native file export and provider-request cap | `alphadiana/harness/_native/deploy/bridge.py`, `configuration.py`, `invocation.py` |

Capability packages never import `workflows`. The benchmark imports only
`benchmarks.base` and `audit`; the harness never imports concrete benchmarks.

## Default-off compatibility

Auditor is experimental and opt-in. Existing configurations need no new fields:
`audit.enabled` defaults to `false`, and ordinary runs do not instantiate the
Auditor, inspect audit checkpoints, repair candidates or add audit report gates.
Omitting `audit` and explicitly setting `audit: {enabled: false}` preserve the
same frozen campaign identity. Unused audit credentials are excluded from the
snapshot. Enabled audits cannot be combined with frozen campaigns or ALE feedback.

The two harness capabilities are independently opt-in:

| Setting | Omitted | Explicitly configured |
| --- | --- | --- |
| `agent.config.max_model_calls` | Preserve existing request, compaction and retry policy. | Enforce a positive request cap; disable compaction and retries in that session. |
| `agent.config.output_files` | Accept the existing bridge response without exports. | Export and validate only the declared UTF-8 files. |

Do not populate these fields globally with `0`, `null` or an empty list as an
opt-out. Omit them. A configured empty export list still selects the new protocol.
Existing `max_turns`, `max_tool_calls`, MCP and runtime settings retain their
independent behavior when the new settings are absent. Request caps cannot be
combined with `runtime_settings`; Auditor rejects that combination for its own
sessions and repair solver before any agent starts. Audit sessions copy the
solver configuration before adding their own budgets and output declarations.

An old Pi image remains usable for ordinary configurations. New caps require
matching usage receipts, and exports require a complete declared-file response;
the host rejects an older bridge that cannot supply them. Rebuild and explicitly
select the new image only for configurations using these features. Turning off
Auditor alone does not remove independently selected harness options from the
KV example: to restore an ordinary configuration, also omit those options and
select its original benchmark/scorer. Original evaluation scores and audit
findings remain separate.

## Run through Diana

Use rootless Podman and a matching current native image (Pi 1.5.0), built from
`alphadiana/harness/_native/deploy/`, because the bridge is copied into the image.
A retained `agent.version` label does not establish the image's installed Pi version.
You also need a separate verifier image with Python 3, Bash, GNU timeout and g++
(C++17). Both image settings need immutable SHA-256 identities. An older agent
image does not report requested output files. Diana refuses its response at the
host boundary instead of silently scoring an empty candidate. Diana does not
launch a model server.

Clone SkySynth at the revision below into `$SKYSYNTH_ROOT`, then set:

- `KV_TASK_ROOT=$SKYSYNTH_ROOT/skydiscover/synthesize/examples/single-machine-kvstore`
- `AUDIT_AGENT_IMAGE` and `AUDIT_VERIFIER_IMAGE`: immutable image IDs.
- `OPENAI_MODEL_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY`: existing endpoint
  settings; the URL must be reachable from the agent container.
- `AUDIT_CASES` and `AUDIT_RESULTS`: new absolute output directories.

```sh
python -m scripts.validation.prepare_auditor_acceptance \
  --upstream "$SKYSYNTH_ROOT" --output "$AUDIT_CASES"
alphadiana validate configs/examples/auditor/kvstore.yaml
alphadiana run configs/examples/auditor/kvstore.yaml
```

The `alphadiana` command is supplied by the Core CLI evaluation group. Diana
reports audit outcomes through the existing summary contract. Each outcome is
logged, and an unfinished, `invalid_run` or `inconclusive` audit adds
`audit_incomplete=...` to `strict_report_issues`. With `strict_report: true`, as
in the example, the normal strict-report failure path rejects the run. Original
scores are unchanged. `single_rollout` exposes an independent `audit` field
beside the original score.

`audit.enabled` defaults to false. Audit currently requires Pi in Podman, the
`skysynth_kvstore` benchmark and scorer, and `task_retries: 0`. Unsupported
combinations fail before any agent is started. Frozen campaigns refuse an
enabled audit, so the audit model's resolved credentials are never snapshotted.
With the audit disabled, campaign digests are unchanged.

The audit model is configured separately under `audit.agent_config`. Candidate
repairs use the original solver settings in fresh sessions, without candidate
extensions or `final_response_retries`. A solver's `max_turns` is retained when
required by its explicit `max_tool_calls`; otherwise repairs omit the old turn
limit and use the audit request allocation. `max_model_calls` caps
provider requests per task/sample attempt across all audit, feedback, mutant,
repair and re-audit sessions. Each capped Pi session disables compaction and
both retry layers. A capped session cannot be combined with `runtime_settings`.
If usage is missing, the full reservation is charged and marked unavailable.

## Evidence, resume and attempt authority

Each verifier subject runs in a fresh container with no network and no root.
Inputs and the root filesystem are read-only, capabilities are dropped, and
scratch space and process counts are bounded. The private reference is compiled
once in a separate container. Reference probe runs link only that object, and
candidate runs receive neither reference source nor object. Aggregate cgroups
default on. Use `scorer.config.cgroup_limits=false` only on hosts lacking the
controllers; that weaker mode is recorded in provenance.

The audit checkpoints each step through `ResultStore` without an `attempt_id`.
Only the Runner's final row carries this attempt's identity, which preserves the
0.2 rule of exactly one terminal row per admitted attempt. Suppose an audit is
interrupted: its checkpoints remain as evidence, but the admitted attempt has no
terminal row. On resume, `AttemptAuthority` refuses the run as uncertain instead
of silently replaying it. Without tracked admissions, a scored but unfinished
audit checkpoint is still not treated as complete.

Follow `artifact_manifest.files.workspace_files` to `audit/summary.json` and to
each version's candidate, session inputs and responses, compiler and test
receipts, validated regression and mutant. A repaired candidate is checkpointed
before re-evaluation and never inherits its parent's score.

A confirmation requires all of the following:

- an actual candidate probe with a completed test failure;
- a matching candidate identity;
- an accepted upstream regression;
- the trusted reference passing that regression;
- the actual candidate failing it;
- at least one mutant failing it.

Compilation errors, crashes and timeouts are not test violations. A
`no_finding` result covers only the recorded probe scope.

One passing probe covers only its own requirement. Each version therefore
runs `audit.probe_sessions` (default 3) independent probe directions in fresh
sessions. Each later session receives `covered.json` with the requirements
already probed without a violation and is told to probe a different one.
When a task declares contract areas, Diana assigns each direction one area
instead of letting the model choose, so every area is probed and none twice.
For `skysynth_kvstore` tasks the benchmark derives the areas mechanically from
the task's own `spec/requirements.json`, by a rule fixed in
`alphadiana/benchmarks/skysynth_kvstore/benchmark.py` before any audit runs:

- every string leaf under `api` and under `consistency_and_recovery` is one
  area, so each list item and each key counts separately;
- `concurrency` and `memory_constraint` are one area each, holding their string
  leaves joined;
- keys starting with `_` are comments and are skipped; other sections
  (hardware, software, operating point, objective, design space) state no
  behavior to check and are not areas.

An area's text is the requirement's own JSON path and text, for example
`api.operations[3]: Delete: Delete a key from the store.`; nothing is
paraphrased or chosen per case. For the pinned example this gives 11 areas.
The list is recorded as `focus_areas` in the audit summary. A version is
`no_finding` only when every area has a passing direction, and each area gets
at most one fresh direction after an exhausted one. A task without areas falls
back to `audit.probe_sessions` model-chosen directions. No other contract text
is added to the probe prompt: `task.md` is already attached verbatim.

After each execution the feedback adds a `diagnosis` that names what the fix
must address, for example that the trusted reference fails the probe, so the
expectation and not the store is wrong. The diagnosis decides nothing.

The first valid finding in a direction fixes its requirement: later fixes
receive `direction.json` and a finding naming another requirement is rejected
as an artifact error. Executions alone decide each attempt. A probe that
passes on both the reference and the candidate covers its requirement whatever
status the model claimed; the claim is recorded as `claim_matches_execution`.
`max_probe_repairs` bounds test-side fixes within one direction. A direction
that spends those fixes without a verdict covers nothing and is reissued, up to
twice `probe_sessions` directions per version. A version is `no_finding` only
when `probe_sessions` directions pass; a violation confirmed in any direction
goes to repair, and a budget spent before enough directions pass is
`inconclusive`.

Each probe session receives `probe_skeleton.cc`, an optional compiling starting
point that holds only mechanics: headers, a `check()` helper, deterministic
values, and store and crash helpers. It names no requirement. Before any
subject runs, Diana type-checks the probe alone (`g++ -fsyntax-only` with
`test.sh`'s language flags) in a fresh verifier container. A compiler error is
returned as `compile_error` feedback; up to `max_compile_fixes` such fixes per
direction do not consume `max_probe_repairs`. The check links and runs nothing,
so it never decides an outcome.

A repaired candidate is type-checked the same way before it becomes a version.
If it does not compile, up to `max_compile_fixes` fresh solver sessions receive
the compiler output and fix only those errors. The first compiling repair, or
the last attempt if none compiles, becomes the new version and is scored as
usual; each check is recorded under the parent's `repair_compile_checks`.

A session starts only when a full `calls_per_session` allocation remains, since
a truncated session cannot finish its outputs. While a repair round remains,
probe sessions also leave `reaudit_reserve_calls` unspent, so a confirmed
violation still has budget for its mutant, the repair and the fresh audit.

## Outcomes and reasons

Each version and the whole audit end in one of four outcomes. `reason` gives
the cause, so these cases stay distinct:

| Case | Outcome | Reasons |
| --- | --- | --- |
| Violation confirmed | `confirmed_violation` | `candidate_violation_and_validated_regression` per version; `confirmed_findings` in the run summary |
| No violation in the recorded scope | `no_finding` | `no_violation_within_recorded_scope` |
| Insufficient evidence | `inconclusive` | `unresolved_findings`, `probe_attempts_exhausted`, `probe_did_not_confirm_violation`, `upstream_validation_not_accepted`, `reference_rejected_regression`, `regression_did_not_reject_candidate`, `no_mutant_rejected`, `regression_timeout`, `missing_contract_or_reproduction`, `missing_candidate_probe`, `missing_regression_validation`, `repair_did_not_pass_retained_regression`, `no_recorded_probes`, `scope_incomplete` |
| Budget exhausted | `inconclusive` | `budget_exhausted` (`budget_exhausted: true`; `stop_detail` names the call, time or cancel limit) |
| Environment failure | `invalid_run` | `execution_error`, `probe_execution_failed`, `regression_execution_failed`, `*_digest_mismatch` |

A model's written suspicion never becomes `confirmed_violation`.

## Reproducing a finding

A confirmed version keeps everything needed to rerun the regression outside
Diana:

- `audit/v<N>/candidate.cc`: the audited candidate;
- `audit/v<N>/validated_probe.cc`: the regression;
- `audit/v<N>/sessions/<k>-mutant/mutant.cc`: the mutant;
- `audit/v<N>/regression/<i>/`: the reference, candidate and mutant receipts
  and `upstream/upstream-validation.json`.

Each receipt records its exact `argv` and input digests. To rerun one by hand,
stage the pinned example's `evaluator/kvstore_interface.h` as
`interface/kvstore_interface.h`, `evaluator/tests/test.sh` as `tests/test.sh`,
the regression as `tests/audit_probe.cc` and the subject as `candidate.cc`.
Then run, from that directory:

```sh
python3 "$SKYSYNTH_ROOT/skydiscover/synthesize/workflow/scripts/run_tests.py" \
  --suite tests --impl candidate.cc --interface interface \
  --test audit_probe.cc --wall-secs 30
```

The trusted reference passes and the candidate and mutant fail. The upstream
acceptance check reruns with the same files:

```sh
python3 "$SKYSYNTH_ROOT/skydiscover/synthesize/workflow/scripts/validate_test.py" \
  --test tests/audit_probe.cc --reference reference.cc --interface interface \
  --timeout 30 --mutant mutant.cc
```

The recorded `upstream-validation.json` receipt holds Diana's exact command;
there the reference is the precompiled `reference.o`.

## Upstream reuse and adaptations

The pinned revision is `skydiscover-ai/skydiscover` commit
`0d932b690670a7e544388ad362e9876c8bd256a0`, licensed under Apache-2.0. Diana
does not vendor upstream files. `load_upstream` reads them from a clean
checkout at that commit and stages them read-only next to the LICENSE file.
Paths below are relative to `skydiscover/synthesize/`.

| Upstream file | Use | Changes |
| --- | --- | --- |
| `workflow/scripts/run_tests.py` | Every reference, candidate and mutant execution | None; invoked as a script |
| `workflow/scripts/validate_test.py` | Regression acceptance | None; invoked as a script |
| `workflow/agents/2-synthesis-loop/auditor.md` | Auditor role, attached verbatim as `upstream-auditor.md` | None to the file; see the prompt adaptations below |
| `examples/single-machine-kvstore/task.md`, `spec/requirements.json`, `evaluator/kvstore_interface.h`, `evaluator/tests/test.sh` | Task contract shown to solver and Auditor | None |
| `examples/single-machine-kvstore/evaluator/tests/<initial_tests>` | Original selected tests | None; only the configured tests are staged |
| `examples/single-machine-kvstore/evaluator/reference_kvstore.cc` | Trusted reference | None; compiled once and never shown to a model or a candidate run |

The Auditor prompt adds only infrastructure facts that `auditor.md` cannot
know, plus bounds the sequential audit needs. Each item has a reason:

| Adaptation | Reason |
| --- | --- |
| Diana executes C++ and returns receipts; no knowledge-base CLI or completeness stamp | The model session has no compiler and the upstream tools are not present |
| `finding.json` fields and exit-code convention for `probe.cc` | Diana must read a finding and a verdict without parsing free text |
| Independent probe directions with `covered.json` and `direction.json` | A single passing probe missed a known defect (pilot runs); one direction covers one requirement |
| Executions decide; the claimed status is only recorded | A claim that disagreed with the executions voided otherwise valid directions |
| `probe_skeleton.cc` and the compile-only check | About one in six probes did not build; fixing them consumed the direction's repairs |
| Full-session floor, reissue bound and `reaudit_reserve_calls` | Truncated sessions and exhausted directions spent the budget before re-audit |

`validate_test.py` and `run_tests.py` logic is not reimplemented. The compile
check only type-checks the probe for feedback and never decides an outcome.
