# Workflow observability (#131)

Current refactor acceptance and known gaps: [workflow-acceptance.md](workflow-acceptance.md).
Diana owns saved-evidence parsing and measurements; AlphaCore owns HTTP presentation and the GUI.
Historical checkpoints below remain evidence for their named source revisions, not the current registry or active jobs.

## Scope and inventory

Current synchronization baseline: Diana `5ab31ac6347898c60ad98290fc83910c0d0d7aca` and Core
`7d96ada7b8e71a1cf54040874c757cc3317071c8`. Inventory comes from
`workflows.setup.components.load_builtin_agents`: 19 registered entries, not directory names.
The earlier 18-entry migration remains historical evidence, not native coverage for the added Bio entry.
The following 14 producer contracts originated in the historical `d4e91e45` inventory. No file under
`alphadiana/harness/` is changed by this feature. Registration and capture do not
start a model, container, benchmark, or training job.

The table describes **available producer contracts**, not completed real-runtime
acceptance. Availability varies by execution mode and failure point. Native
estimates and rolling-log observations must not become complete measured totals.

| Registry name | Existing producer / retained evidence | Usage | Important limits |
| --- | --- | --- | --- |
| `direct_llm` | `direct_llm/agent.py`: request messages, response JSON, assistant/reasoning records | Provider usage | One model request; no internal reasoning visibility |
| `studio_llm` | Frozen Studio asset manifest, actual request/response and streamed usage through Core generation | Provider usage when retained | One generation per task; skill availability, loading and supplied bytes remain separate provenance |
| `pi` | Native Podman boundary: projected messages, response JSON; optional native training capture | Reported native totals | Timeout may retain no interactions; training capture is optional |
| `deepseek_harness` | Same shared Podman boundary; DeepSeek event projection | Reported native totals | Same limits; raw streaming chunks are not separate model calls |
| `openclaw` | `openclaw/agent.py`: request/messages, selected session, workspace and gateway artifacts | Response usage or verified selected-session usage | Different execution modes retain different evidence |
| `opencode` | `opencode/agent.py`: tool/message projection, native JSONL and prompt artifacts | Verified native step records where retained | Session/task matching required; no token estimate fallback |
| `zeroclaw` | `zeroclaw/agent.py`, `zeroclaw/trace.py`: projected events, native IDs/timestamps, native log | Provider totals if supplied; rolling native usage is partial | Event IDs are not provider tool-call IDs; log completeness unproven |
| `sweagent` | `sweagent.py`: projected history, retained native trajectory, provider summaries, exit status | Provider capture usage when retained; native tokenizer estimates otherwise | Estimates exclude tool-call output; control exits are not model responses |
| `swebench_docker` | `container_patch/agent.py`: backend-dependent request/response, tool and workspace records | Depends on selected backend | A registry entry has several modes; no blanket full-trace claim |
| `terminus2` | `terminus2/agent.py`: Harbor trajectory/result, verifier snapshot, projected tool interactions | Harbor reported totals when available | Failed trials may have partial trajectory only |
| `terminal_bench2_docker` | `direct_llm/terminal.py`: messages, execution trajectory and workspace | Not populated uniformly | Terminal transcript does not establish model-request dependencies |
| `terminal_bench2_openclaw` | `openclaw/terminal.py`: session/tool projection and native artifacts | Available native evidence only | Common response does not always populate usage |
| `terminal_bench2_opencode` | `opencode/terminal.py`: projected trajectory, native output and prompt | Verified native step records where retained | Requires retained task-bound output |
| `terminal_bench2_zeroclaw` | `zeroclaw/terminal.py`: projected/native events and artifacts | Available totals; partial log diagnostics separate | Native tool starts/results may lack correlation IDs |
| `terminal_bench2_pi_harbor` | `pi/harbor.py`: imported Pi trajectory, request audit, Harbor result references | Harbor usage and reported cost | Read-only external artifacts may be unavailable after relocation |

Refactored registry additions:

| Registry name | Evidence in this migration | Explicit limit |
| --- | --- | --- |
| `direct_bio` | Shared retained-response and observation contract; continuous scoring belongs to the canonical Bio scorer | Native Bio inspection acceptance in #152 remains pending; no Bio model/service run was performed |
| `apollo` | Historical public integration result reopens: 39 input / 3 output tokens, correct answer 55 | Not a new registry-runner native evaluation; no complete internal timing |
| `direct_vla` | Shared response/record/graph contract | No representative native result located; user confirms none exists |
| `apollo_direct_vla` | Shared response/record/graph contract | No representative native result located; no VLA service started |
| `apollo_robotics` | Shared response/record/graph contract | No representative native result located; no robot episode executed |
| `apollo_robot_pi` | Shared response/record/graph contract | No representative native result located; no served robot episode executed |

All entries share Runner admission/solve boundaries, `AgentResponse`, result
storage, and final scoring. New registered harnesses automatically inherit those
boundaries. Native parsing belongs in results/analysis, never inside the harness.

## Delivery stages

1. Inventory and explicit evidence coverage (this document).
2. Shared attempt clocks, retained raw observations, offline all-attempt metrics,
   information-flow graph and an explicit adapter contract.
3. Dashboard graph, timeline, attempt selection and workflow comparison.

## Acceptance evidence

Existing captured fixtures include OpenCode tool messages, ZeroClaw 0.6.9 native
events, DeepSeek streaming events, and Harbor/SWE-agent failures under
`tests/fixtures`. Constructed common-contract tests cover the registry separately;
they do **not** prove that all native runtimes have been exercised.

Current real-run comparison, all-harness artifact coverage, recording-overhead
evidence and remaining acceptance items are tracked in
[workflow-acceptance.md](workflow-acceptance.md). No GPU or paid model campaign
is authorized merely by this implementation.

## Using the first implementation

Shared Runner observations are enabled by default. To compare instrumentation
overhead, set `metadata: {observe_workflow: false}` in the run configuration (or
the equivalent `ad.runner(metadata={"observe_workflow": False})`). This disables
the new clock metadata and raw-evidence sidecar without changing harness calls.
Existing `wall_time_sec` and normalized trace semantics are preserved.

```python
import alphadiana as ad
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.information_flow import related_nodes

saved = Artifacts("results/example.jsonl")
report = ad.analyzer(saved).compute()["analyses"]["workflow"]
attempt = saved.records(latest=False)[0]
graph = saved.information_flow(attempt)
upstream = related_nodes(graph, "output", direction="upstream")
# ad.analyzer([saved, another_run]).export(...) exports the comparison tables.
```

The workflow plugin exports `summary`, `attempts`, `samples`, `windows`,
`outcomes`, and `requests`.
Strict resource totals are null when coverage is incomplete; `observed_*`
columns expose partial amounts. Rescoring follows digest-verified execution
history, retaining failed attempts. A changed/unavailable source makes history
unverified and suppresses complete-cost/throughput claims rather than blocking
existing score analysis.

Attempt timing starts at worker admission and ends when solve returns/raises,
including sandbox acquisition but excluding independent scoring. Sample elapsed
time spans first admission to last solve termination, including retry/resume
gaps; it is wall-clock based. Dispatch windows include inline scoring,
persistence, retry backoff and per-task cleanup. They exclude run-level setup
and teardown. Their throughput denominators are deliberately labeled. A resumed
window never counts successes from earlier windows. Unfinished/crashed attempts
without a persisted result are not reconstructed as measured durations.

Dashboard: open a run's **Workflow efficiency & information flow** tab; select
an attempt, inspect the graph/timeline, or inspect coverage and dispatch windows.
The existing run comparison page includes workflow metrics. API routes:
`GET /api/runs/{run_id}/workflow` and
`GET /api/runs/{run_id}/workflow/graph?task_id=...&sample_index=...&attempt_id=...`.
An omitted attempt ID selects the latest saved attempt of that sample.

### Adding an evidence adapter

The common parser is the automatic fallback for all current and future harnesses.
For an additional format, register a callable with
`register_trace_adapter("new_harness", parse_events)` before analyzer/dashboard
startup, or pass `adapter=parse_events` to `Artifacts.information_flow`. It gets
detached copies of the saved record and preserved evidence and returns events
with stable IDs, `inputs`, `outputs`, explicit `depends_on` and optional
`parent_id`, timing and source references. See `results/information_flow.py` and
the parallel/verification/repair adapter fixture in `tests/analysis/test_workflow.py`.
Both API and dashboard use the same registered projection. No harness or UI
implementation needs changing for a new registered parser.

### Limits of this delivery

Fine-grained graphs are only as complete as existing evidence. Common message
projection does not infer request-context consumption from sequence order,
cross-agent causality, blocking waits, file versions, or a critical path.
Unknown tool correlations remain disconnected and diagnostic. Repeated
occurrences remain distinct. The current UI supports whole-workflow and explicit agent/stage grouping.
Observed timing/path diagnostics do not certify an incomplete workflow critical
path. Arbitrary native log formats still need evidence adapters and captured
fixtures; the common-contract registry test is not full native-runtime coverage.

Local validation: 201 relevant regression tests passed with UTF-8 Python and
localhost test services; frontend production build and changed-component lint
passed. Headless Chrome verified graph selection/detail linkage and mobile layout
with captured OpenCode message evidence. Test fixtures are not benchmark scores.
The A800 validation copy and future outputs belong under
`/validation/issue131`, isolated from the existing AlphaHebe submodule.


### 2026-10-30 23:35 SGT: native graphs and failed-generation usage

Real native scored coverage is 12/14, which does not mean twelve successful solutions or complete observation coverage. Terminal-OpenClaw passed the unmodified db-wal-recovery verifier (score 1, 270.33 s). Its retained native session supplies 12 model responses, 11 tool calls and 11 returns with explicit matching IDs. Original normalized results had lost those return IDs; the observation layer now reads the task/attempt/session-bound artifact without changing the harness. Aggregate usage is 191,544 input / 1,738 output tokens from a SHA/execution/task-bound exclusive-service ledger. Native per-request usage remains unknown: the runtime wrote zero placeholders, which the graph explicitly rejects. Aggregate counters are not split into fabricated per-request counts.

PiHarbor now has a bound native graph with 2 model responses and 1 bash call/return. Its already validated 3,776 input / 156 output counters and real score 0 remain unchanged. Shared structured-message projection preserves native IDs, reasoning evidence and return data; local configured zero prices are not billed USD.

The ordinary OpenClaw truncated AIME attempt had native session usage zero despite 16,384 captured generated tokens. It now reopens as 7,473 input / 16,384 output from the strict ledger; without adequate measured evidence the value is unknown. Genuine uncontradicted measured zero remains zero. The two failed SWEbench Docker trials retain 185/16,384 and 185/32,768 input/output tokens respectively; neither produced a patch or valid score. Their failed work must not disappear from efficiency accounting. The latter took 577.02 s; this is request/workflow timing, not a steady decode benchmark. No further larger-budget retry is queued.

Validation: 213 analysis/engine tests plus 47 API tests passed on A800 after installing the repository's optional matplotlib dependency in the isolated venv. Earlier missing-dependency and command-path failures remain in separate logs. The 501 harness source files still match the original archive byte for byte. Deployed source hashes and real-data reopen checks: artifacts/pi-observation-20261030/source-receipt-v2.json and deployed-proof-v2.json. No code/test execution occurred on Windows, and no commit or push was made.

GPU6 was released after the completed remaining-three batch. SWE-agent remains pending: the Python builder-image download recovered through the server proxy, and a bounded CPU runtime build is in progress. The derivative uses the same official scorer-base image, official SWE-ReX 1.4.0, a two-job compiler limit, and private runtime storage. artifacts/remaining-runtime-20261030/swerex-recovery-v3-state.json controls this preparation. Only a passing native SWE-ReX health preflight can launch the queued single-task SWE-agent controller; it rechecks GPU6 identity and idleness. Remaining work includes both SWE harnesses, remaining graph/failed-work coverage and production overhead validation. Two-hour progress monitoring stays active.


### 2026-10-30T23:48:03.270051+08:00 SWE runtime preparation update

The v3 runtime image build compiled Python successfully but failed while downloading SWE-ReX dependencies inside the build container (PyPI TLS EOF). No SWE-agent model task started. The preserved failure is swerex-recovery-v3-state.json / swerex-image-build-v3.log. A bounded v4 preparation now downloads CPython 3.11 binary wheels on A800 through its server proxy, records wheel hashes, and installs them offline in the derived runtime image. Active CPU state: artifacts/remaining-runtime-20261030/swerex-recovery-v4-state.json; process receipt swerex-recovery-v4-process.json. The queued SWE-agent controller now requires swerex-runtime-preflight-v4.json ready=true before checking GPU6 and starting its single task. No automatic model retry or repeated completed native task is authorized by this recovery.


### 2026-10-31 01:20 SGT: SWE-agent native coverage and runtime preflights

Scored native execution coverage is now 13/14, with SWEbench Docker remaining. The completed sweagent-client-native-20261031 run made 17 model requests and 16 tool calls/returns. Provider-captured usage exactly matches the exclusive service counters: 193,694 input / 1,172 output tokens. Native tokenizer estimates (148,357 / 242) exclude tool-call output and are not substituted for measured totals. The native agent exited with exit_cost after 17 requests despite max_calls=16: its own limit check happens after the call. It autosubmitted an empty patch, scored 0, and did not solve the issue. Empty-patch scoring is not evidence of running the official test suite. Agent wall time was 158.26 seconds; its workflow-average tokens/s must not be described as steady decode speed. Configured native zero prices remain unknown billed cost.

The initial graph counted 17 model_response parents. This was subsequently corrected: the final native cost-limit exit is a control event, leaving 16 retained model responses, 16 tool calls and 16 returns; the provider capture separately proves 17 requests/responses. Previously native assistant turns labeled tool_use were undercounted as model responses. A captured SWE-agent regression and a standalone-tool non-duplication regression accompany the observation-only correction. 262 analysis/API/engine tests passed on A800. Source and actual-result reopen proof: artifacts/swe-tools-preflight-20261031/source-receipt.json and sweagent-observation-proof.json. No harness or scorer changes; 501 harness files still match the initial archive.

Preserved failures: sweagent-native-20261030 timed out installing tree-sitter in the benchmark Python3.6 environment before any model request (306.34s, measured zero input/output). Its controller also imported the wrong installed Diana package; explicit repo imports restore the saved failure audit in posthoc-observation, without changing its original results. The next sweagent-tools-native attempt was deliberately stopped after repeated missing-mcp client errors, again before model requests. Its interrupted lifecycle and service ledger remain; there is no finalized result row, so no invented row or per-task ledger binding was created.

The successful native environment uses isolated Python3.11 tools, offline tree-sitter0.21.3/tree-sitter-languages1.10.2 wheels, and private-image bash functions that retain benchmark Python3.6 for shell python/python3. Official ToolHandler install/state/editor-view CPU checks passed; no upstream tool source was patched. The upstream reset_commands setting is not consumed in this version and is not relied on. Existing LiteLLM1.106.6 gained its declared mcp extra in the isolated SWE-agent venv, pip check passed, and a real tool-request construction to a reserved non-listening loopback port verified dependency loading without a mock response or model request.

For the remaining SWEbench Docker harness, its existing OpenCode mode is being prepared after two direct_llm attempts produced no patch. Native OpenCode1.3.2/version/host-loopback checks passed. A task-private Podman create wrapper selects host networking; no shared network configuration is changed. The native runner uses Python APIs unavailable in the benchmark's3.6 environment, so a derived base uses Python3.11 only for run_opencode.sh helpers through BASH_ENV, while ordinary model shells retain3.6. The CPU proof must also confirm effective context/input/output limits40960/24576/16384 before a single bounded native GPU run is allowed. This is a different native agent strategy, not a controlled speed comparison with direct_llm. All execution and testing remain on A800; Windows only receives synchronized source copies. Monitoring stays active; full feature/overhead acceptance remains unfinished.


### A800 implementation checkpoint (2026-10-31)

All 14 registered harnesses now have real native execution and a valid scoring-path result. This is not a claim that all tasks were solved, all backend modes work, or every official test suite ran. SWEbench Docker's final native direct_llm variant used service-side `enable_thinking=false`: one request, 187 input / 242 output tokens, 4.748 seconds of harness time, finish_reason=stop. Its generated patch failed official patch application and scored 0; no official tests ran. The native OpenCode backend remains blocked by an existing ground_truth string/dict mismatch; harness code and evaluator criteria remain unchanged.

The SWE-agent control-exit adapter requires retained task/attempt-bound native evidence, validates the replay task identity, and distinguishes synthetic cost-limit exit and observation events from model responses. Without that evidence, an ambiguous exit remains an assistant event with an explicit diagnostic. The earlier 17-response graph proof is superseded by `artifacts/swe-control-observation-20261031/deployed-proof.json`: 16 retained responses, 16 tool calls/returns, one control exit, and one native control observation. A seventeenth provider response was not retained in native history. Its content and links are not invented.

New `workflow.outcomes` tables separate correct, incorrect, and unscored attempt resource costs. Each amount has observed/complete totals and missing counts. These are all-attempt work totals within a verified result history, not elapsed time or automatically merged costs across independently configured experiments. The failed OpenCode batch with 221 successful internal model requests and 202,610 input / 161,889 output tokens still has batch-only attribution; it is not divided into guessed task costs.

New `workflow.requests` tables read existing provider summaries through the retained workspace boundary, join request/response by unique call_id (not line position), check capture counts when complete provenance is declared, and retain missing or conflicting-zero usage as unknown. The captured SWE-agent regression has 17 request rows totaling 193,694 input / 1,172 output tokens. Provider summaries expose usage and counts, not full message contents or reliable joins to native history.

Information-flow responses now include `timing`: leaf-behavior duration coverage, totals by recorded kind, longest observed known-duration dependency chain, longest timed nodes, and interval overlap/concurrency grouped by an explicitly declared clock_domain. Untimed nodes, missing clock identity, cycles, and missing dependencies remain visible. The observed chain is not certified as the complete workflow critical path; global critical_path_sec remains unknown. Interval gaps are gaps between recorded intervals, not proof of idle or waiting time. Adapters may emit clock_domain with started_at and duration_sec; timestamps from unrelated clocks are never aligned by assumption.

The Dashboard exposes outcome-cost and model-request tables, timing coverage, and explicit agent/stage ownership folding. Collapsing a recorded group preserves aggregate external dependency boundaries; it does not create stages from message order. Expanding restores the original node identities. Where no ownership groups are recorded, the group control is disabled. Unknown-clock intervals are listed without aligning their bars.

Validation before deployment: 276 relevant Python tests; three frontend folding tests; frontend production build and changed-component lint. `artifacts/workflow-analysis-extension-20261031/api-proof-v2.json` verifies identical API/analysis metrics and graphs for 14 harnesses, 15 result sources and 18 records. `failure-cost-audit.json` retains per-file outcome accounting for 27 failure-containing result files. It is not a complete campaign bill and does not invent finalized rows for crashed attempts. Real Firefox UI checks run only on A800, with screenshots and receipts under `artifacts/workflow-ui-20261031`.

A separate bounded production-overhead experiment has completed in `artifacts/observability-overhead-v2-20261031`. It uses one previously unused AIME task (index 3), four intentional off/on/on/off replicas, the same Qwen3.5-27B BF16 MTP-2 service and sampling, 32,768 output cap per request, and no automatic retries. It records CLI process completion with a waiter clock, ResultStore append time, artifact bytes, provider TTFT/decode counters, and sampled GPU6 board power/utilization/memory. Board energy is an estimate including idle power, not kernel time or billed cost. A generic warmup does not establish fully warmed task kernels. Output, reasoning and usage must be compared before interpreting the small-sample overhead; no statistical bound or full generated-token identity is claimed. GPU startup is gated on completed CPU checks and two independent idle/identity checks. The completed experiment and exact scope are summarized in workflow-acceptance.md. Broader real-case provenance acceptance remains pending; do not close #131 on smoke coverage alone.


### 2026-10-31 14:29 SGT: overhead complete and single-request provenance

The bounded off/on/on/off experiment completed with four correct, untruncated replicas, equal retained request/response/reasoning content and token usage, and automatic release of its own GPU6 service. Median CLI times were 213.443 s off and 213.406 s on; append time increased by about 3 ms and artifact size by 0.25%. This small single-task result is not a statistical overhead limit or a claim about every harness. Detailed results and all remaining acceptance criteria are linked from workflow-acceptance.md.

DirectLLM's observation adapter now links recorded request-message data to its single successful response and retained reasoning. It reuses persisted trace normalization and handles both raw workflow_evidence and normalized historical records; it does not infer a request from arbitrary message order. Repeated matching response contents remain unassociated with an explicit diagnostic. Its single-call contract is never applied to Terminal Direct's accumulated history. No new model calls or harness changes were needed.

Validation: 283 relevant Python tests, fresh API/offline equality across 14 harnesses/18 records, and deployed reopen checks for all four overhead artifacts. Receipts are in artifacts/direct-request-provenance-20261031/source-receipt-v3.json and deployed-proof-v3.json. Earlier raw/normalized attribution failures remain recorded and superseded. The generic graph already retained reasoning evidence; this change supplies request attribution rather than claiming that reasoning was previously absent. A real tool-result-to-next-request chain and verifier-feedback/output binding remain explicit follow-up acceptance work.


### 2026-10-31 16:45 SGT: native verifier feedback and protocol-derived context

Terminal Direct and Terminal OpenClaw now project retained native verifier logs/rewards into their task-attempt graphs, including final prediction binding only under the native reward-return contract. The runtime reference explicitly lacks a retained filesystem version; verifier wall time is unknown. Metadata external paths are not read by the graph. Malformed verifier evidence leaves a diagnostic and preserves authoritative results.

Terminal Direct's fixed-version append-only contract reconstructs ten request contexts from the matching saved histories. All such relations, including shell-command-to-batch association, are labeled protocol-derived rather than raw per-request capture. They are dotted in the UI, survive folding as a separate edge class, and are excluded from observed dependency-path timing. Other harnesses do not inherit this inference. Missing request contexts remain unknown.

The workflow root detail displays original reported evidence alongside the same verified attempt-resource table used by the summary. No alternate ledger or billing calculation is added. Browser validation covers these measured counters, real verifier detail, tool-result upstream tracing, and mobile layout. 293 relevant Python tests and four frontend group tests passed; build/lint and 14-harness real API/offline equality passed. See workflow-acceptance.md for receipts, limitations, and final review status.

## First-delivery compatibility completion (2026-10-31)

The final bounded review and fixes are documented in workflow-acceptance.md; receipts are under artifacts/final-readiness-20261031. Analysis/API/engine checks: 309 passed; import/layout/domain compatibility: 28 passed. The frontend build/lint and A800 Firefox desktop/mobile checks passed. All 501 harness files still match the original snapshot byte for byte.

The graph endpoint accepts optional execution_index, taken directly from workflow.tables.attempts. It selects within the same verified/deduplicated execution history as metrics, including legacy retries and failed executions retained through rescoring. Existing task/sample/attempt filters remain enforced. Without the new selector the endpoint retains its latest-matching behavior. This index is a read-time ordinal, not a persisted identity; refresh the report after changes to a source history.

Artifacts.execution_history attaches execution_origin to its returned copies (never rewrites saved results). This identifies the original result JSONL through digest-verified rescore links. Exclusive-service usage extraction uses that origin when reading rescored results, then still validates the original ledger's result digest, execution/task identity, one-record scope and complete counters. No identity means no ledger recovery. Corrupt optional observation files and malformed graph fields are diagnosed while preserving authoritative results.

First-delivery implementation and acceptance are complete with the declared native visibility limits. No code was committed or pushed, no issue comment or closure was published, and no new model calls were made during the final review.

## Summary token consistency fix (2026-10-31)

The run-detail page now owns one Workflow response, shared by the top SummaryCard and WorkflowPanel. Total Input Tokens and Total Output Tokens use the same complete all-attempt totals as the workflow table. They no longer read the legacy raw token aggregate. Missing, incomplete, loading and unavailable measurements display Unknown; measured zero remains 0. Numbers are shown without abbreviation, with grouping separators in the top card.

A800 build/lint and six actual Firefox cases passed: the real Terminal-OpenClaw db-wal-recovery workflow (191,544 input / 1,738 output), missing usage, measured zero, partial coverage, failed-attempt plus successful-retry totals, and unavailable workflow analysis. Each case made one shared workflow request. Browser evidence, screenshots, and source hashes are under artifacts/summary-token-fix-20261031. The first validation fixture omitted the native artifact directory when copying the run; that failure is retained, and the final fixture preserves the original relative evidence paths. All code/testing ran on A800, with no model calls or harness changes.

## Readable information-flow inspection (2026-10-31)

The dashboard combines identical evidence-gap diagnostics with occurrence counts and readable explanations. Unknown diagnostic messages remain visible. Node display names distinguish model replies, tool calls, arguments, returned data, verification and reasoning. Numbering is a display aid per node type/kind; it does not assert temporal order or change stored identities.

Node details render arguments as fields and text returns as readable multiline content. Only explicit consumes/produces data edges establish tool inputs/returns; ownership and neighboring messages do not. Missing payloads remain unavailable. Empty text, empty containers, false and zero remain distinguishable. Original node data, linked payloads and provenance remain in a collapsed raw-evidence section. Strings are rendered as text, not HTML; non-text structured payloads remain inspectable.

Ten frontend regressions, build/lint, and A800 Firefox validation passed. The unchanged real Terminal-OpenClaw db-wal-recovery artifact supplied 11 tool calls; every call opened its arguments and return content. The first command is ls -la /app/ and its output includes main.db-wal. Twelve identical token diagnostics merge into one item, alongside two other missing-evidence categories. Mobile document width 438px fits the 450px viewport. Evidence and screenshots: artifacts/graph-display-fix-20261031. No harness edits or model calls; all execution occurred on A800.


### Interaction-round display (2026-11-01T10:44:23.886372+08:00)

The default information-flow view now groups retained model replies and explicitly attributable tool actions into round cards. Text, reasoning, arguments and tool returns are hidden until a node is selected; selection opens a readable details drawer. The full evidence graph remains available. Round ordering is presentation order of retained replies, not an observed timeline or proof of a dependency. Argument provenance remains recorded or protocol-derived; unresolved ownership stays separate, and missing cross-round dependencies are labeled explicitly. Verification and other retained actions are displayed separately without inventing dependencies.

Validation used the unchanged Terminal OpenClaw db-wal-recovery workflow: 12 reply groups, 11 linked tool actions, and 11 unavailable between-round dependencies. All 11 tool drawers, model reasoning, full-graph switching, and mobile layout passed real Firefox checks on A800. Seventeen frontend tests, build and lint passed. Zero model requests; no harness or scoring changes. Evidence: `artifacts/round-view-20261101/browser-proof.json` and `source-receipt.json`.


### Node canvas correction (2026-11-01T11:01:45.465679+08:00)

The default Workflow canvas now uses a dotted node canvas with round groups, model/tool/verification/output nodes, evidence-backed connectors and a details drawer. It replaces the round-card list while preserving its explicit ownership rules. Users can drag the background to pan, drag nodes to rearrange, zoom, fit all nodes, and reset the layout. Display positions never change persisted evidence or event order. Payload and transport nodes are collapsed only along explicit produces/consumes/control paths; projection stops at each visible action and cannot traverse a workflow root or ownership edges. Recorded and protocol-derived paths stay distinguishable. Missing inter-round links stay disconnected and labeled. The full evidence graph is retained.

Same unchanged Terminal OpenClaw workflow: 12 retained replies and 11 tool calls, with 11 unestablished cross-round links. A800 Firefox verified real mouse drag/pan/zoom/fit, all 11 tool drawers, model reasoning, full-graph switching, and mobile layout. All 23 frontend tests, build and lint passed. Drawer open/close preserves canvas position across minor scrollbar-width changes. Initial browser failure and final passing proof are retained in `artifacts/node-canvas-20261101`. No model requests, harness changes, scoring changes, commits or pushes.


### AIME and agent lanes (2026-11-01T11:27:02.039756+08:00)

Real AIME browser acceptance passed on preserved runs: DirectLLM aime_4 (answer 70, correct) has one model reply and no tools; OpenCode aime_2 (answer 62, correct) now reuses the existing native message parser and retains five replies with four explicitly owned bash calls. Original records and scoring are unchanged.

Canvas agent lanes use explicit agent_id or unambiguous recorded ownership, never reply count or role order. Cross-agent data/control links retain evidence, and send/receive nodes expose actual message content plus sender/recipient. Unknown ownership remains separate. The OpenCode agent-session observer accepts only a task/execution/result-SHA-bound native 1.3.2 SQLite export; child-parent IDs, message/part IDs, delegated prompt equality and unique return content must agree. It does not invent the receiving provider request context.

282 Python analysis/API/observation tests, 27 frontend tests, build and lint passed on A800. The lane browser contract uses explicitly constructed test data and is NOT real multi-agent acceptance. A bounded native coordinator/solver/reviewer AIME index4 trial is prepared in `artifacts/native-multiagent-20261101`: one task, no task retries, 8192 output/request, 40000 generated-token guard, 12-provider-request guard, 900s harness / 1000s outer deadline. GPU6 is occupied; the controller waits for verified idle before starting MTP-2. Real multi-agent UI acceptance remains pending. Native configuration references: https://opencode.ai/docs/agents/ ; the installed CLI was checked directly.


### Gantt timeline (2026-11-01T11:57:02.245115+08:00)

Workflow now defaults to Timeline / Gantt; the interactive Workflow canvas and full evidence graph remain selectable. Native OpenCode step start/finish and tool execution timestamps are projected into a source-bound clock domain. Agent turns include nested tools/waiting and are not model-only decode latency. All interval alignment and leaf overlap segments come from the shared backend timing analysis. The timeline shows parent spans separately, supports time zoom, leaf filtering, explicit-agent grouping and readable node details. Unknown/inconsistent timing is unplaced; separate clocks are not synchronized. Blank spans are unobserved, not proven idle; overlap is not evidence of concurrent GPU decoding.

Real AIME OpenCode aime_2 (unchanged correct answer 62): five turns plus four tools, 168.726s observed interval span versus 173.341s harness wall time. Four parent spans are excluded from leaf concurrency. The longest native tool took 60.117s inside a 65.229s turn. Captured leaf intervals do not overlap (peak 1); incomplete spans prevent a whole-workflow parallelism claim. DirectLLM aime_4 has no comparable internal interval clock and displays Unknown alignment without invented bars. Constructed two-agent overlap browser coverage demonstrates highlighting only; it does not substitute for pending real multi-agent acceptance.

A800 validation: 293 Python analysis/API/observation tests, 27 frontend tests, build/lint, real AIME tool/direct browser checks and constructed overlap check passed. Mobile widths stayed within viewport. Original 501 harness files are byte-identical. No new model requests. Evidence: `artifacts/gantt-20261101/source-receipt.json`. Native multi-agent controller is still waiting for GPU6; select Workflow canvas for its lane review, or Timeline / Gantt for actual shared-clock intervals when captured.


## Refactored provider capture and native artifact portability (2026-11-09)

An optional adjacent `<run>.provider-capture.json` uses schema version 1 and
scope `single_workflow_provider_capture`. It binds the SHA256 of a single
original result row to `execution_id`, `task_id`, and `sample_index`.
Each unique `call_id` retains the actual request (`model`, `messages`), available
response content/tool-call IDs, reported usage, status, finish reasons, and optional
start/end timestamps with an explicit `clock_domain`. `complete` declares whether
every request was captured; missing usage still makes complete totals Unknown.

Complete parent and child request usage replaces parent-only native totals once,
never adds both sources. Partial captures preserve known request usage as observed
lower bounds, while complete totals and resources per correct result remain
Unknown. Generated text or tool calls contradicting zero output usage invalidate
that zero. Wrong hashes, duplicate identities, malformed contexts, and ambiguous
joins remain explicit failures or unavailable attribution.

OpenCode 1.3.2 native child-session identity and exact task tool-call IDs connect
delegation records. A provider response lacking a native message ID can be
associated only by a unique match of text, model, and native usage; that relationship
is explicitly protocol-derived. Exact delegated prompt and recipient matching is
also labeled derived. Matching never uses call order. A captured request context
proves receipt of data, not the model's internal use of it.

Provider HTTP intervals include queueing, transfer, and waits. Native agent turns
may include tools and delegation. Their separate clock domains are displayed
separately; parent spans do not enter native leaf overlap counts. HTTP overlap
does not prove simultaneous GPU decoding, and no complete critical path is claimed.

Pi Harbor read-only references retain original trial paths, byte counts, and
SHA256 identities. After relocation, verified copies may be stored beneath
`<run>/artifacts/retained/<sha256>/<filename>`. Snapshot analysis freezes those
bytes and preserves original trial identity checks. Location-only manifest
metadata (`gateway_log_source`, `bridge_log_source`, `workspace_root`,
`artifact_root`) is not mistaken for a local file to copy. Arbitrary absolute
string file references still fail rather than silently widening access.

Rescoring follows the verified original execution and capture companion without
charging another attempt. Request provenance points to retained source files,
not disposable analysis directories. Observation adapters remain outside harness
code; no new instrumentation callback is required.

A retained native OpenCode Task delegation makes parent-only step usage a lower
bound, even if the parent record reports a token total. Without a complete bound
provider capture or exclusive-service ledger, whole-workflow totals remain
Unknown and observed parent usage is retained separately. Child sessions are
never implicitly free.

Saved Bio provider exports, produced/supplied evidence and scientific-score boundaries: [workflow-bio-inspection.md](workflow-bio-inspection.md).
