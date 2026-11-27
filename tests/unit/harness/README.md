# Harness runtime tests

Exercise agents, process and provider boundaries, failures, tool sessions and
training capture. The environment child covers task and container lifecycle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`environments/`](environments/README.md) | Check workspace ownership, runtime cleanup, file capture and supported process or container boundaries. |
| [`fixtures/`](fixtures/README.md) | The saved legacy capture pickle record is used to check historical record decoding and class ownership. |
| [`test_apollo_adapter.py`](test_apollo_adapter.py) | 6 test functions covering real apollo three task scoring replay and public input; repeated task ids have separate execution evidence. |
| [`test_apollo_optional.py`](test_apollo_optional.py) | 1 test functions covering adapter import has no apollo or hebe dependency. |
| [`test_capture_api.py`](test_capture_api.py) | 6 test functions covering version gate is cold and record has no optional consumer imports; actual native producer round trip keeps projected evidence. |
| [`test_capture_ownership.py`](test_capture_ownership.py) | 7 test functions covering canonical records have direct pickle owners; record reader has no transport batch or optional runtime import. |
| [`test_core_provenance.py`](test_core_provenance.py) | 3 test functions covering historical harbor results path uses the live owner; harbor tool can import the live owner without core. |
| [`test_deepseek_shell.py`](test_deepseek_shell.py) | 12 test functions covering shell mode rejects invalid values; pi cannot silently accept deepseek shell mode. |
| [`test_deepseek_training.py`](test_deepseek_training.py) | 6 test functions covering deepseek wire adapter preserves model input and native ids; deepseek rejects policy changes and unknown metadata. |
| [`test_direct_llm_provider_parameters.py`](test_direct_llm_provider_parameters.py) | 7 test functions covering explicit null temperature omits sampling controls; null request timeout disables sdk and inherited stream deadline. |
| [`test_direct_vla_agent.py`](test_direct_vla_agent.py) | 8 test functions covering invalid runtime config does not start worker; explicit unbounded or finite stream deadline. |
| [`test_direct_vla_native.py`](test_direct_vla_native.py) | 29 test functions covering metadata subset is type exact; libero input preserves harness image orientation. |
| [`test_direct_vla_provenance.py`](test_direct_vla_provenance.py) | 13 test functions covering clean checkout at the pinned revision matches; another revision or a modified checkout is refused. |
| [`test_direct_vla_worker.py`](test_direct_vla_worker.py) | 13 test functions covering success stops inside chunk and retains inputs predictions actions; unsupported runtime fails the stream before any episode. |
| [`test_disabled_tools.py`](test_disabled_tools.py) | 4 test functions covering disable tools is an explicit boolean; disable tools rejects non boolean before effects. |
| [`test_harbor_trace_projection.py`](test_harbor_trace_projection.py) | 5 test functions covering native projection excludes prompts and observations from actions; harbor unknown role is not silently an assistant. |
| [`test_macos_generation_sandbox.py`](test_macos_generation_sandbox.py) | 6 test functions covering strict policy; only fixed local model endpoint. |
| [`test_macos_process_ownership.py`](test_macos_process_ownership.py) | 10 test functions covering detached protected double fork is reclaimed; recovery after controller death preserves sibling. |
| [`test_native_api.py`](test_native_api.py) | 10 test functions covering public port import does not load runtimes; candidate path rejects unsafe inputs. |
| [`test_native_call_budget.py`](test_native_call_budget.py) | 6 test functions covering finalization is opt in; last real call finalizes without mutating history or native tokens. |
| [`test_native_delivery.py`](test_native_delivery.py) | 9 test functions covering truncated attach uses exact owned response; complete attach needs no recovery. |
| [`test_native_exports.py`](test_native_exports.py) | 11 test functions covering export only declared utf8 files and report missing; export configuration rejected before runtime. |
| [`test_native_harnesses.py`](test_native_harnesses.py) | 13 test functions covering reject unsupported runtime and configuration; candidate digest and symlinks. |
| [`test_native_network_deadline.py`](test_native_network_deadline.py) | 2 test functions covering network preflight preserves task deadline contract; training network deadline preserves capture admission. |
| [`test_native_ownership.py`](test_native_ownership.py) | 4 test functions covering native classes and extracted objects have canonical identity; canonical runtime and evidence patches reach actual solve. |
| [`test_native_podman_network.py`](test_native_podman_network.py) | 8 test functions covering server version selects native network before create; unreadable or unqualified server refuses before create. |
| [`test_native_process.py`](test_native_process.py) | 21 test functions covering native cleanup kills descendant ignoring sigterm; real process attachment and trace without podman. |
| [`test_native_provider_capture.py`](test_native_provider_capture.py) | 6 test functions covering native capture preserves request and closes on failure; capture disabled keeps direct native url. |
| [`test_native_registry_integration.py`](test_native_registry_integration.py) | 1 test functions covering fresh registry keeps native and api adapters. |
| [`test_native_runtime.py`](test_native_runtime.py) | 7 test functions covering real pi compaction sampling and shell budget; real baseline and plugin. |
| [`test_native_token_id_logprobs.py`](test_native_token_id_logprobs.py) | 10 test functions covering observed ids and values preserved without response rewrite; default native mode preserves request and values. |
| [`test_openclaw_integrity_guard.py`](test_openclaw_integrity_guard.py) | 2 test functions covering metadata guard and supported timeout; old task and tool listing do not taint current response. |
| [`test_openclaw_responses.py`](test_openclaw_responses.py) | 4 test functions covering runtime enables native image endpoint without changing chat; multiple image sources and text are preserved. |
| [`test_opencode_configuration.py`](test_opencode_configuration.py) | 9 test functions covering agent markdown cannot override canonical controls; agent markdown rejects invalid frontmatter. |
| [`test_opencode_container_contract.py`](test_opencode_container_contract.py) | 4 test functions covering native container config preserves limits and permissions; explicit version is installed and observed. |
| [`test_opencode_preparation.py`](test_opencode_preparation.py) | 19 test functions covering preparation is reused without run inputs; concurrent preparations publish one completed image. |
| [`test_opencode_proxy_auth.py`](test_opencode_proxy_auth.py) | 1 test functions covering cli capture authenticates to provider. |
| [`test_opencode_recovery_status.py`](test_opencode_recovery_status.py) | 2 test functions covering native completed recovery does not become adapter failure; partial or unverified recovery still fails. |
| [`test_opencode_trace.py`](test_opencode_trace.py) | 5 test functions covering swebench docker legacy agent and packaged launch assets; cli events preserve distinct text tool calls and errors. |
| [`test_opencode_usage.py`](test_opencode_usage.py) | 2 test functions covering usage sums distinct native steps and deduplicates events; unreported or conflicting usage is not invented zero cost. |
| [`test_packaged_native_fixture.py`](test_packaged_native_fixture.py) | 3 test functions covering packaged fixture preserves tool capture stream auth and shutdown; legacy fixture is the packaged implementation. |
| [`test_pi_bash_timeout.py`](test_pi_bash_timeout.py) | 5 test functions covering invalid bash timeout rejected; deepseek rejects bash timeout. |
| [`test_pi_budget_runtime.py`](test_pi_budget_runtime.py) | 8 test functions covering incompatible pi fails before generation; supported pi preserves configured budget. |
| [`test_pi_context_window.py`](test_pi_context_window.py) | 19 test functions covering pi preserves native compaction budget; invalid context window fails before launch. |
| [`test_pi_final_response.py`](test_pi_final_response.py) | 3 test functions covering invalid retries; incompatible capture or budget. |
| [`test_pi_generation_recovery.py`](test_pi_generation_recovery.py) | 1 test functions covering real pi generation retry does not reexecute tools. |
| [`test_pi_harbor_integration.py`](test_pi_harbor_integration.py) | 13 test functions covering pi trace extracts final visible answer; harbor timeout keeps diagnostics if process group has exited. |
| [`test_pi_isolation.py`](test_pi_isolation.py) | 6 test functions covering proxy forwards only model routes with the host key; bridge routes reach the host sockets without the model key. |
| [`test_pi_jsonl_framing.py`](test_pi_jsonl_framing.py) | 3 test functions covering pi jsonl preserves unicode; pi jsonl preserves record and whitespace handling. |
| [`test_pi_mcp_tool_session.py`](test_pi_mcp_tool_session.py) | 40 test functions covering real mcp result receipt replay and owned cleanup; grants schema budget and tool errors. |
| [`test_pi_model_api.py`](test_pi_model_api.py) | 4 test functions covering default provider api is chat completions; responses api is written to the provider. |
| [`test_pi_progress.py`](test_pi_progress.py) | 11 test functions covering live before exit and exact input output; projection separates thoughts tools and visible text. |
| [`test_pi_progress_container.py`](test_pi_progress_container.py) | 1 test functions covering live rootless spool and canonical packet. |
| [`test_pi_request_budget.py`](test_pi_request_budget.py) | 6 test functions covering explicit model call budget is validated; budget extension aborts before extra provider request. |
| [`test_pi_runtime_settings.mjs`](test_pi_runtime_settings.mjs) | Runtime or build resource for test pi runtime settings; consumed by the adjacent implementation. |
| [`test_pi_runtime_settings.py`](test_pi_runtime_settings.py) | 8 test functions covering public runtime validation rejects two sampling authorities; public final delivery validation preserves training guard. |
| [`test_pi_thinking_configuration.py`](test_pi_thinking_configuration.py) | 12 test functions covering budget requires integer and final output space; disabled or unknown level is rejected. |
| [`test_pi_tokenize_retry.mjs`](test_pi_tokenize_retry.mjs) | Runtime or build resource for test pi tokenize retry; consumed by the adjacent implementation. |
| [`test_pi_tokenize_retry.py`](test_pi_tokenize_retry.py) | 2 test functions covering packaged tokenizer policy; pinned pi never generates until tokenizer succeeds. |
| [`test_pi_training.py`](test_pi_training.py) | 24 test functions covering capture forces plan and keeps native ids and attestation; capture accepts pi store flag without forwarding capture state. |
| [`test_pi_training_compaction.py`](test_pi_training_compaction.py) | 3 test functions covering training disables compaction before pi launch; nontraining preserves inherited compaction. |
| [`test_pi_turn_budget.py`](test_pi_turn_budget.py) | 12 test functions covering remaining turns and time refresh without mutating history; twentieth tool turn keeps existing hard abort. |
| [`test_runtime_skill_assets.py`](test_runtime_skill_assets.py) | 5 test functions covering copy bundled skill keeps upstream reference readmes; copy custom skill keeps its readme. |
| [`test_zeroclaw_runtime.py`](test_zeroclaw_runtime.py) | 2 test functions covering real pinned zeroclaw bridge starts with native python3; podman readiness queries models without solver probe. |
| [`test_zeroclaw_trace.py`](test_zeroclaw_trace.py) | 9 test functions covering captured tool trace has real actions and observed usage; partial or malformed usage is not a total. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/harness` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
