# Refactored workflow observability acceptance

This is a local migration candidate for Diana #131, not a publication or a claim
of complete research qualification. Diana base: 40bcee3f6aaeaaad42446616b51aab5de5a3c791.
Core base: fec20a00578b830850b399fd4d66b6e24e13a709.
The GitHub issue was already closed on 2026-11-03; this migration changes neither
that state nor its comments. Tests and code execution run on A100 CPU.
After the user's no-GPU instruction, no additional inference is allowed.

## Acceptance matrix

Evidence paths below are relative to the migration workspace's artifacts/closeout.

| #131 criterion | Current status | Evidence and limit |
| --- | --- | --- |
| Every harness inventoried | Partial runtime qualification | registry-coverage.json lists all 18 entries. Common graph contracts cover 18; saved native executions cover the original 14. Apollo has historical public-integration evidence, not a fresh registry-native run. Three robotics entries lack representative native artifacts. |
| No harness modifications | Source-verified | source-receipt.json compares every harness file with the fixed original archive; integration adapters are also unchanged. Invocation options and independent runtime settings are recorded in trial protocols. |
| Future harness support | Verified shared contract | Existing interfaces inherit shared clocks, storage, basic graph and metrics. Unit tests exercise a new registered subject and an observation-only native-format adapter. OpenCode sessions and provider-capture parsing add no harness instrumentation. |
| Per-harness coverage declared | Verified inventory with gaps | legacy-reopen-matrix.json and registry-coverage.json include sources, usage totals, graph fields and diagnostics. Unsupported internals remain Unknown. |
| Real graph with tool and verifier feedback | Verified saved Terminal case | Terminal OpenClaw, official reward 1: 12 model turns, 11 tool calls/returns, retained verifier output. Environment content version and full verifier wall time remain unknown. |
| Provenance and receiving request | Verified with labeled derivation | Real native Task/session IDs establish send/return identity. Exact call IDs and captured contexts establish tool-result receipt. Text/model/usage-equivalent native-response joins and exact delegated-prompt joins are explicitly derived. |
| Complex interactions | Verified fixtures plus real multi-agent | Tests cover branches/joins, retry, timeout, feedback/repair and independent attempts. Real native-parallel-3 has three sessions, two sends, two returns and overlapping child turns. No claim of a real repair-loop campaign. |
| Offline reconstruction across harnesses | Partial new-registry runtime evidence | 14 native harnesses, 15 sources and 18 saved rows reopen in current analysis and service paths with identical metrics/graphs. Robotics data is absent. Historical results are not fresh runs of every backend mode. |
| Accounting and parallel aggregation | Verified deterministic tests | Missing vs zero, partial usage, retries, resumption, rescoring, nested ownership and frozen evidence tests. Captured child usage is included once; rescoring does not create another execution charge. |
| Linked views | Verified real browser | Real AIME, Terminal and multi-agent workflows agree with API/offline evidence. Node parameters/returns, message sender/recipient/body, per-call usage, Gantt and mobile layout are tested. |
| Workflow comparison | Bounded paired evidence | paired-comparison exports JSON, canonical CSV and SVG. Same aime_2, scorer, model, sampling and 12,288 total output-token budget. Strategies/system prompts and per-call allocation differ; shared service load/cache are uncontrolled. One paired problem only. |
| Compatibility and observation isolation | Verified scoped regression | Historical native files, external Pi artifacts, failures and rescoring remain readable. Invalid observations preserve original results and emit diagnostics. Unavailable native context is not inferred by message order. |
| Recording overhead | Bounded CPU replay | cpu-recording-profile-v2: ten repeats per arm per workflow through public Runner over retained AIME/Terminal responses. Stable saved content; zero new model calls. This does not qualify full inference, container, or capture-gateway overhead. |
| Delivery checks and documentation | Local only | Source receipt, Python/Core GUI/frontend checks, real screenshots, protocols and adaptation documentation. No commit, push, issue, PR or external handoff is performed. |

## Real multi-agent result

native-parallel-3 uses native OpenCode 1.3.2 on a shared pre-existing Qwen endpoint
advertised as qwen3.8-27b-fp8. No weights or model server are hosted by this task.
AIME aime_2: correct answer 62; 161.744 seconds measured solve boundary;
four provider requests, 9,318 input and 4,310 output tokens.
Three native sessions identify coordinator, solver-a and solver-b.
Two Task delegations and their two returns are linked to actual child sessions.

Native leaf-turn overlap peaks at 2 after parent turns and Task waiting spans are
excluded. Captured provider HTTP intervals peak at 3, briefly including the
coordinator's still-open stream and two child requests. That measures active HTTP
lifetimes, including transfer/waiting, not three simultaneously decoding models.
Native and observer clock domains are displayed separately and never merged
without an explicit alignment contract. Full critical path remains Unknown.

The request table has four separately attributed rows. A uniquely matched model
node displays the same single-call measured usage and provenance; workflow totals
already include it. Unmatched or ambiguous attribution remains unavailable.

## Failures and incomplete work

- Native parallel trial 2 returned no visible answer after 2,048 output tokens.
  Its agent_empty_output status and measured 1,684 input / 2,048 output tokens remain.
- An earlier Direct trial's streaming response exceeded the observer capture-size
  guard; subsequent budget refusal produced runtime_error. Complete usage is
  Unknown, not zero. The partial response and failure remain archived.
- Direct aime_3 finished correctly. Parallel aime_3 was interrupted when the user
  prohibited GPU use. Three completed request audits retain 2,348 known output
  tokens; the interrupted final request's complete consumption and final score
  are Unknown. No finalized result row is fabricated.
- No native results exist for direct_vla, apollo_direct_vla or apollo_robotics.
  User confirms there is no additional source. No VLA model or robot environment
  is started for this migration.
- Monetary cost, unavailable queue/cache details, internal reasoning, missing
  artifact versions and missing clock alignment remain Unknown. One paired math
  problem cannot establish performance superiority or general multi-agent quality.

The latest scope is CPU-only local delivery. Additional native robotics evaluation,
a second completed multi-agent comparison task, and full inference-path overhead
qualification require data/resources outside that scope and remain unclaimed.
