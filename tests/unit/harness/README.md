# Harness runtime tests

Exercise agents, process and provider boundaries, failures, tool sessions and
training capture. The environment child covers task and container lifecycle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`sandboxes/`](sandboxes/README.md) | Check workspace ownership, runtime cleanup, file capture and supported process or container boundaries. |
| [`fixtures/`](fixtures/README.md) | The saved legacy capture pickle record is used to check historical record decoding and class ownership. |
| [`test_apollo_adapter.py`](test_apollo_adapter.py) | Checks real apollo three task scoring replay and public input; repeated task ids have separate execution evidence. |
| [`test_apollo_optional.py`](test_apollo_optional.py) | Checks adapter import has no apollo or hebe dependency. |
| [`test_capture_api.py`](test_capture_api.py) | Checks version gate is cold and record has no optional consumer imports; actual native producer round trip keeps projected evidence. |
| [`test_capture_ownership.py`](test_capture_ownership.py) | Checks canonical records have direct pickle owners; record reader has no transport batch or optional runtime import. |
| [`test_core_provenance.py`](test_core_provenance.py) | Checks historical harbor results path uses the live owner; harbor tool can import the live owner without core. |
| [`test_deepseek_shell.py`](test_deepseek_shell.py) | Checks shell mode rejects invalid values; pi cannot silently accept deepseek shell mode. |
| [`test_deepseek_training.py`](test_deepseek_training.py) | Checks deepseek wire adapter preserves model input and native ids; deepseek rejects policy changes and unknown metadata. |
| [`test_direct_llm_provider_parameters.py`](test_direct_llm_provider_parameters.py) | Checks explicit null temperature omits sampling controls; null request timeout disables sdk and inherited stream deadline. |
| [`test_direct_vla_agent.py`](test_direct_vla_agent.py) | Checks invalid runtime config does not start worker; explicit unbounded or finite stream deadline. |
| [`test_direct_vla_native.py`](test_direct_vla_native.py) | Checks metadata subset is type exact; libero input preserves harness image orientation. |
| [`test_direct_vla_provenance.py`](test_direct_vla_provenance.py) | Checks clean checkout at the pinned revision matches; another revision or a modified checkout is refused. |
| [`test_direct_vla_worker.py`](test_direct_vla_worker.py) | Checks success stops inside chunk and retains inputs predictions actions; unsupported runtime fails the stream before any episode. |
| [`test_disabled_tools.py`](test_disabled_tools.py) | Checks disable tools is an explicit boolean; disable tools rejects non boolean before effects. |
| [`test_harbor_trace_projection.py`](test_harbor_trace_projection.py) | Checks native projection excludes prompts and observations from actions; harbor unknown role is not silently an assistant. |
| [`test_macos_generation_sandbox.py`](test_macos_generation_sandbox.py) | Checks strict policy; only fixed local model endpoint. |
| [`test_macos_process_ownership.py`](test_macos_process_ownership.py) | Checks detached protected double fork is reclaimed; recovery after controller death preserves sibling. |
| [`test_native_api.py`](test_native_api.py) | Public native validation, candidate digests, lazy imports, process/platform contracts, and bounded identity-checked cleanup. |
| [`test_native_call_budget.py`](test_native_call_budget.py) | Checks finalization is opt in; last real call finalizes without mutating history or native tokens. |
| [`test_native_delivery.py`](test_native_delivery.py) | Checks truncated attach uses exact owned response; complete attach needs no recovery. |
| [`test_native_exports.py`](test_native_exports.py) | Declared work-file exports, size and path limits, bridge compatibility, forged-response rejection, and retention before teardown. |
| [`test_native_harnesses.py`](test_native_harnesses.py) | Native configuration and candidate admission, public-task transport, container cleanup, interruption, and separation of runtime failures from scores. |
| [`test_native_network_deadline.py`](test_native_network_deadline.py) | Checks network preflight preserves task deadline contract; training network deadline preserves capture admission. |
| [`test_native_ownership.py`](test_native_ownership.py) | Checks native classes and extracted objects have canonical identity; canonical runtime and evidence patches reach actual solve. |
| [`test_native_podman_network.py`](test_native_podman_network.py) | Checks server version selects native network before create; unreadable or unqualified server refuses before create. |
| [`test_native_process.py`](test_native_process.py) | Owned host-process execution, descendant cleanup, PID reuse protection, explicit executable selection, partial evidence, and timeout attribution. |
| [`test_native_provider_capture.py`](test_native_provider_capture.py) | Checks native capture preserves request and closes on failure; capture disabled keeps direct native url. |
| [`test_native_registry_integration.py`](test_native_registry_integration.py) | Checks fresh registry keeps native and api adapters. |
| [`test_native_runtime.py`](test_native_runtime.py) | Opt-in pinned Podman runtimes against a deterministic model, covering Pi controls, attachments, cleanup, and native training capture. |
| [`test_native_token_id_logprobs.py`](test_native_token_id_logprobs.py) | Checks observed ids and values preserved without response rewrite; default native mode preserves request and values. |
| [`test_openclaw_integrity_guard.py`](test_openclaw_integrity_guard.py) | Checks metadata guard and supported timeout; old task and tool listing do not taint current response. |
| [`test_openclaw_responses.py`](test_openclaw_responses.py) | Checks runtime enables native image endpoint without changing chat; multiple image sources and text are preserved. |
| [`test_opencode_configuration.py`](test_opencode_configuration.py) | Checks agent markdown cannot override canonical controls; agent markdown rejects invalid frontmatter. |
| [`test_opencode_container_contract.py`](test_opencode_container_contract.py) | Checks native container config preserves limits and permissions; explicit version is installed and observed. |
| [`test_opencode_preparation.py`](test_opencode_preparation.py) | Checks preparation is reused without run inputs; concurrent preparations publish one completed image. |
| [`test_opencode_proxy_auth.py`](test_opencode_proxy_auth.py) | Checks cli capture authenticates to provider. |
| [`test_opencode_shipped_configs.py`](test_opencode_shipped_configs.py) | Checks every shipped OpenCode recipe and campaign variant passes OpenCode validation; `alphadiana validate` rejects streaming=false and presence_penalty in a fresh interpreter. |
| [`test_opencode_recovery_status.py`](test_opencode_recovery_status.py) | Checks native completed recovery does not become adapter failure; partial or unverified recovery still fails. |
| [`test_opencode_trace.py`](test_opencode_trace.py) | Checks swebench docker legacy agent and packaged launch assets; cli events preserve distinct text tool calls and errors. |
| [`test_opencode_usage.py`](test_opencode_usage.py) | Checks usage sums distinct native steps and deduplicates events; unreported or conflicting usage is not invented zero cost. |
| [`test_packaged_native_fixture.py`](test_packaged_native_fixture.py) | Checks packaged fixture preserves tool capture stream auth and shutdown; legacy fixture is the packaged implementation. |
| [`test_pi_bash_timeout.py`](test_pi_bash_timeout.py) | Checks invalid bash timeout rejected; deepseek rejects bash timeout. |
| [`test_pi_budget_runtime.py`](test_pi_budget_runtime.py) | Checks incompatible pi fails before generation; supported pi preserves configured budget. |
| [`test_pi_context_window.py`](test_pi_context_window.py) | Pi compaction, context and sampling settings, modalities, transient retries, provider diagnostics, and training-setting conflicts. |
| [`test_pi_final_response.py`](test_pi_final_response.py) | Checks invalid retries; incompatible capture or budget. |
| [`test_pi_generation_recovery.py`](test_pi_generation_recovery.py) | Checks real pi generation retry does not reexecute tools. |
| [`test_pi_harbor_integration.py`](test_pi_harbor_integration.py) | Checks pi trace extracts final visible answer; harbor timeout keeps diagnostics if process group has exited. |
| [`test_openclaw_gateway.py`](test_openclaw_gateway.py) | Authenticated runtime/service readiness, rejected credentials and failure envelopes, and managed token resolution. |
| [`test_pi_isolation.py`](test_pi_isolation.py) | Checks proxy forwards only model routes with the host key; bridge routes reach the host sockets without the model key. |
| [`test_pi_jsonl_framing.py`](test_pi_jsonl_framing.py) | Checks pi jsonl preserves unicode; pi jsonl preserves record and whitespace handling. |
| [`test_pi_mcp_tool_session.py`](test_pi_mcp_tool_session.py) | MCP grants and value bindings, authenticated registration, exact replay, request budgets, receipts, isolation, and owned session shutdown. |
| [`test_pi_model_api.py`](test_pi_model_api.py) | Checks default provider api is chat completions; responses api is written to the provider. |
| [`test_pi_progress.py`](test_pi_progress.py) | Checks live before exit and exact input output; projection separates thoughts tools and visible text. |
| [`test_pi_progress_container.py`](test_pi_progress_container.py) | Checks live rootless spool and canonical packet. |
| [`test_pi_request_budget.py`](test_pi_request_budget.py) | Checks explicit model call budget is validated; budget extension aborts before extra provider request. |
| [`test_pi_runtime_settings.mjs`](test_pi_runtime_settings.mjs) | Network-free Node assertions for Pi request settings, tokenizer budgeting, reasoning fields, tool declarations, and transport handling. |
| [`test_pi_runtime_settings.py`](test_pi_runtime_settings.py) | Checks public runtime validation rejects two sampling authorities; public final delivery validation preserves training guard. |
| [`test_pi_thinking_configuration.py`](test_pi_thinking_configuration.py) | Checks budget requires integer and final output space; disabled or unknown level is rejected. |
| [`test_pi_tokenize_retry.mjs`](test_pi_tokenize_retry.mjs) | Node tokenizer retry, cancellation, and request-budget checks invoked by the Python harness tests with a runtime-module path. |
| [`test_pi_tokenize_retry.py`](test_pi_tokenize_retry.py) | Checks packaged tokenizer policy; pinned pi never generates until tokenizer succeeds. |
| [`test_pi_training.py`](test_pi_training.py) | Native SFT/GRPO capture, policy attestation, token IDs, authenticated retry replay, group completeness, configuration, and legacy batches. |
| [`test_pi_training_compaction.py`](test_pi_training_compaction.py) | Checks training disables compaction before pi launch; nontraining preserves inherited compaction. |
| [`test_pi_turn_budget.py`](test_pi_turn_budget.py) | Checks remaining turns and time refresh without mutating history; twentieth tool turn keeps existing hard abort. |
| [`test_runtime_skill_assets.py`](test_runtime_skill_assets.py) | Bundled guide/bytecode exclusion, upstream reference retention, custom-folder preservation, and consistent campaign snapshots. |
| [`test_runtime_skill_gif_validator.py`](test_runtime_skill_gif_validator.py) | GIF duration and dimension validation, cancellation propagation, unexpected failures, and real animation metadata. |
| [`test_zeroclaw_runtime.py`](test_zeroclaw_runtime.py) | Checks real pinned zeroclaw bridge starts with native python3; podman readiness queries models without solver probe. |
| [`test_zeroclaw_trace.py`](test_zeroclaw_trace.py) | Checks captured tool trace has real actions and observed usage; partial or malformed usage is not a total. |
| [`test_direct_bio_celloracle.py`](test_direct_bio_celloracle.py) | Checks grn ridge and multistep propagation match closed form; self edges and inactive grn are rejected. |

## SWE-agent saved evidence

[test_sweagent_evidence.py](test_sweagent_evidence.py) checks retained native
control events, task identity and unsupported parameter evidence offline.

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/harness` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
