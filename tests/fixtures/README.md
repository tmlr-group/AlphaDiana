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
| [`aime-opencode-native.json`](aime-opencode-native.json) | JSON resource with `record`, `events`, `source_sha256` fields. |
| [`direct-llm-reasoning-evidence.json`](direct-llm-reasoning-evidence.json) | JSON resource with `schema_version`, `trajectory`, `request_messages`, `reasoning_trajectory` fields. |
| [`direct-llm-reasoning.json`](direct-llm-reasoning.json) | JSON resource with `task_id`, `agent_name`, `trajectory`, `reasoning_trajectory` fields. |
| [`harbor-dbwal-provider-failure.json`](harbor-dbwal-provider-failure.json) | JSON resource with `source`, `source_sha256`, `task_name`, `exception_info` fields. |
| [`harbor-terminal-native.json`](harbor-terminal-native.json) | JSON resource with `provenance`, `record`, `result`, `trajectory` fields. |
| [`mcp_apollo_bio_factory.py`](mcp_apollo_bio_factory.py) | Trusted constructed artifact factory for the installed Apollo MCP entrypoint. |
| [`mcp_task_server.py`](mcp_task_server.py) | Deterministic MCP subprocess for transport/ownership tests, no scientific claim. |
| [`mmmu-choice-smoke.json`](mmmu-choice-smoke.json) | JSON resource with `source_commit`, `source_sha256`, `captured_records` fields. |
| [`native_deepseek_events.json`](native_deepseek_events.json) | JSON array used by the adjacent owner. |
| [`opencode-1.3.2-encoded-tool-turn.json`](opencode-1.3.2-encoded-tool-turn.json) | JSON resource with `provenance`, `trajectory` fields. |
| [`opencode-1.3.2-tool-turn.json`](opencode-1.3.2-tool-turn.json) | JSON array used by the adjacent owner. |
| [`pi-harbor-native.json`](pi-harbor-native.json) | JSON resource with `provenance`, `record`, `trial`, `events` fields. |
| [`sweagent-native.json`](sweagent-native.json) | JSON resource with `source_result_sha256`, `record`, `service_counts`, `native_control_source_sha256` fields. |
| [`sweagent-provider-capture.json`](sweagent-provider-capture.json) | JSON resource with `source`, `metadata`, `requests`, `responses` fields. |
| [`sweagent-unsupported-params.json`](sweagent-unsupported-params.json) | JSON resource with `info`, `trajectory`, `history` fields. |
| [`tb2-startup-timeout.json`](tb2-startup-timeout.json) | JSON resource with `task_id`, `benchmark_name`, `score_status`, `score` fields. |
| [`terminal-direct-verifier.json`](terminal-direct-verifier.json) | JSON resource with `task_id`, `sample_index`, `run_id`, `agent_name` fields. |
| [`terminal-openclaw-native.json`](terminal-openclaw-native.json) | JSON resource with `problem`, `session_id`, `events` fields. |
| [`terminal-openclaw-round-graph.json`](terminal-openclaw-round-graph.json) | JSON resource with `source_sha256`, `nodes`, `edges` fields. |
| [`terminal-openclaw-tool-graph.json`](terminal-openclaw-tool-graph.json) | JSON resource with `source_sha256`, `nodes`, `edges` fields. |
| [`terminal-openclaw-verifier.json`](terminal-openclaw-verifier.json) | JSON resource with `task_id`, `sample_index`, `run_id`, `agent_name` fields. |
| [`terminal-opencode-native.json`](terminal-opencode-native.json) | JSON resource with `record`, `events` fields. |
| [`topics-contract.json`](topics-contract.json) | JSON resource with `schema`, `provenance`, `cohort`, `published_map` fields. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
