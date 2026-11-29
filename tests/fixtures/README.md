# Shared test records

Saved JSON and JSONL records supply reproducible agent, harness and scoring
inputs. Benchmark-specific fixtures live in their own child directories.

Console output and sample identifiers in shared transcript fixtures are normalized
to English. These parser fixtures are not verbatim execution evidence.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`ale_native/`](ale_native/README.md) | The DFS source fixture stands in for a candidate submission in native benchmark tests. |
| [`zeroclaw/`](zeroclaw/README.md) | Captured from ZeroClaw 0.6.9 with Qwen/Qwen3.5-27B on 2026-09-28 UTC. |
| [`aime-opencode-native.json`](aime-opencode-native.json) | OpenCode task/trajectory fixture for delegated-agent graphs and usage attribution. |
| [`direct-llm-reasoning-evidence.json`](direct-llm-reasoning-evidence.json) | Direct-model request/reasoning evidence for request-graph alignment tests. |
| [`direct-llm-reasoning.json`](direct-llm-reasoning.json) | Direct-model trajectory for request-graph and reasoning-node tests. |
| [`harbor-dbwal-provider-failure.json`](harbor-dbwal-provider-failure.json) | Harbor provider-failure fixture for native baseline error classification. |
| [`harbor-terminal-native.json`](harbor-terminal-native.json) | Harbor result and terminal trajectory for native graph projection tests. |
| [`mcp_apollo_bio_factory.py`](mcp_apollo_bio_factory.py) | Trusted constructed artifact factory for the installed Apollo MCP entrypoint. |
| [`mcp_task_server.py`](mcp_task_server.py) | Deterministic MCP subprocess for transport/ownership tests, no scientific claim. |
| [`mmmu-choice-smoke.json`](mmmu-choice-smoke.json) | MMMU answer variants for exact-match choice-format regression tests. |
| [`native_deepseek_events.json`](native_deepseek_events.json) | DeepSeek event stream for native reasoning capture and offline workflow metrics. |
| [`opencode-1.3.2-encoded-tool-turn.json`](opencode-1.3.2-encoded-tool-turn.json) | Encoded OpenCode tool turn for canonical workflow decoding tests. |
| [`opencode-1.3.2-tool-turn.json`](opencode-1.3.2-tool-turn.json) | OpenCode tool turn for request attribution and round-count measurements. |
| [`pi-harbor-native.json`](pi-harbor-native.json) | Pi/Harbor events and task records for native call-graph and usage projections. |
| [`sweagent-native.json`](sweagent-native.json) | SWE-agent result and control evidence for native analysis and coverage checks. |
| [`sweagent-provider-capture.json`](sweagent-provider-capture.json) | Provider request/response capture for SWE-agent sampling and reasoning attribution. |
| [`sweagent-unsupported-params.json`](sweagent-unsupported-params.json) | Unsupported-parameter failure fixture for native adapter error reporting. |
| [`tb2-startup-timeout.json`](tb2-startup-timeout.json) | Terminal-Bench startup timeout fixture for failed-attempt validity tests. |
| [`terminal-direct-verifier.json`](terminal-direct-verifier.json) | Direct verifier attempt for terminal reward and verifier-flow projection tests. |
| [`terminal-openclaw-native.json`](terminal-openclaw-native.json) | OpenClaw terminal events used to reconstruct the native request/tool graph. |
| [`terminal-openclaw-round-graph.json`](terminal-openclaw-round-graph.json) | Saved round-level graph projection associated with the OpenClaw terminal fixture. |
| [`terminal-openclaw-tool-graph.json`](terminal-openclaw-tool-graph.json) | Saved tool-level graph projection associated with the OpenClaw terminal fixture. |
| [`terminal-openclaw-verifier.json`](terminal-openclaw-verifier.json) | OpenClaw verifier attempt for terminal reward and verifier-flow projection tests. |
| [`terminal-opencode-native.json`](terminal-opencode-native.json) | OpenCode terminal record for native analysis projections. |
| [`topics-contract.json`](topics-contract.json) | Recorded action-topic taxonomy, cohort, and published-map contract for analysis reference. |

Parent guide: [Test ownership](../README.md).
