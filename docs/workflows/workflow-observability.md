# Workflow observability (#131)

Current refactor acceptance and known gaps: [workflow-acceptance.md](../validation/workflow-acceptance.md).
Diana owns saved-evidence parsing and measurements; AlphaCore owns HTTP presentation and the GUI.
Historical checkpoints below remain evidence for their named source revisions, not the current registry or active jobs.

## Scope and inventory

The inventory follows the built-in agent registry loaded by `workflows.setup.components.load_builtin_agents`. The registry test checks coverage when a harness is added.

The table describes **available producer contracts**, not completed real-runtime
acceptance. Availability varies by execution mode and failure point. Native
estimates and rolling-log observations must not become complete measured totals.

| Registry name | Existing producer / retained evidence | Usage | Important limits |
| --- | --- | --- | --- |
| `direct_llm` | `direct_llm/agent.py`: request messages, response JSON, assistant/reasoning records | Provider usage | One model request; no internal reasoning visibility |
| `studio_llm` | Frozen Studio asset manifest, actual request/response and streamed usage through Core generation | Provider usage when retained | One generation per task; skill availability, loading and supplied bytes remain separate provenance |
| `pi` | Native Podman boundary: projected messages, response JSON; optional native training capture | Reported native totals | Timeout may retain no interactions; training capture is optional |
| `deepseek_harness` | Same shared Podman boundary; DeepSeek event projection | Reported native totals | Same limits; raw streaming chunks are not separate model calls |
| `gears` | [GEARS adapter](../../extensions/bio/src/alphadiana_bio/_diana/harness/gears/agent.py) retains the prediction artifact reference and run metadata | Unavailable | The benchmark scorer produces the score from the saved prediction artifact |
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
| `apollo_robot_pi` | Served Apollo robotics episode and Pi evidence | Native runner evidence where retained | Requires the robotics extension and the configured served runtime |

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
[workflow-acceptance.md](../validation/workflow-acceptance.md). No GPU or paid model campaign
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
the parallel/verification/repair adapter fixture in `tests/unit/analysis/test_workflow.py`.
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

The [observability checkpoints](../validation/workflow-observability-history.md) record earlier runs and provider-capture validation. The [saved Bio inspection guide](../../extensions/bio/docs/workflows/workflow-bio-inspection.md) explains how to read retained provider evidence.
