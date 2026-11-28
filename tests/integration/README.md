# Cross-component tests

Exercise CLI, provider, runtime, evaluator and persistence boundaries
together. Fixture directories contain saved inputs for reproducible cases.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`fixtures/`](fixtures/README.md) | The frozen Issue 139 result records supply historical inputs for migration and saved-output checks. |
| [`test_acceptance_completion_order.py`](test_acceptance_completion_order.py) | Checks concurrent completion preserves task sample coverage; matrix rejects extra persisted attempts. |
| [`test_acceptance_manifest.py`](test_acceptance_manifest.py) | Acceptance-matrix completeness, frozen input drift, portable asset hashes, and ordinary Runner configuration validation. |
| [`test_ale_native_macos.py`](test_ale_native_macos.py) | Opt-in macOS ALE parity, candidate failures, private-input isolation, and exact trusted-worker cleanup without model calls. |
| [`test_analysis_shutdown.py`](test_analysis_shutdown.py) | Checks exited child permission race requires missing group; live child permission error remains visible. |
| [`test_apollo_direct_vla_robodojo.py`](test_apollo_direct_vla_robodojo.py) | Checks official exclusion is distinct from failure and runtime error. |
| [`test_apollo_direct_vla_runner.py`](test_apollo_direct_vla_runner.py) | Checks interrupted third case keeps verified outcomes visible. |
| [`test_bio_kg_pi.py`](test_bio_kg_pi.py) | Checks kg generated configuration binds candidate values; real pi calls kg and reads the returned evidence. |
| [`test_bio_apollo_evaluation.py`](test_bio_apollo_evaluation.py) | A constructed PerturbHD task through Diana's Apollo agent and task-owned Bio MCP session, scored only with the closed receipt. |
| [`test_bio_pi_evaluation.py`](test_bio_pi_evaluation.py) | Constructed PerturbHD tasks through Pi, Apollo MCP, protected scoring, saved reports, and identity-bound resume refusal. |
| [`test_cli_analysis.py`](test_cli_analysis.py) | CLI/Python analysis parity, comparison exports, input validation, export admission, and explicit judge failures. |
| [`test_cli_run.py`](test_cli_run.py) | Checks run reaches config validation; run routes rock preflight. |
| [`test_dashboard_analysis.py`](test_dashboard_analysis.py) | Dashboard HTTP analysis through real workers, protected exports, malformed evidence, judge admission, crashes, and shutdown. |
| [`test_direct_vla_batch_protocol.py`](test_direct_vla_batch_protocol.py) | Checks batch produces protocol fields diana scores. |
| [`test_direct_vla_docs.py`](test_direct_vla_docs.py) | Checks direct vla example validates through the public entry point; both examples reference the recipe. |
| [`test_direct_vla_runner.py`](test_direct_vla_runner.py) | Synthetic-worker Direct VLA process plumbing, episode evidence, stream failures, invalid configuration, and descendant cleanup. |
| [`test_domain_ownership.py`](test_domain_ownership.py) | Shared settings, temporary SWE context, optional math behavior, OpenClaw capture, and runtime-skill path resolution. |
| [`test_skydiscover_runner.py`](test_skydiscover_runner.py) | Constructed EvoX verifiers with real local isolation, public projections, runtime admission, score attribution, and cleanup. |
| [`test_installation_entrypoints.py`](test_installation_entrypoints.py) | Source installer selection and offline dispatch using verified synthetic wheel bundles, including registry and manifest failures. |
| [`test_issue139_frozen_results.py`](test_issue139_frozen_results.py) | Checks historical result views match frozen main without rewriting evidence. |
| [`test_layer_boundaries.py`](test_layer_boundaries.py) | Independent benchmark, scorer, and agent discovery across the shared task-contract boundary. |
| [`test_layout_compatibility.py`](test_layout_compatibility.py) | Canonical analysis/resource owners, cold optional imports, dashboard job persistence, latest-attempt validation, and recovered result statistics. |
| [`test_main_review_regressions.py`](test_main_review_regressions.py) | Streaming deadlines, logprob sidecars, shared report denominators, and concurrent job-log ownership using local fixtures. |
| [`test_math_optimization_container.py`](test_math_optimization_container.py) | Checks exported pack verification scoring and replay. |
| [`test_native_baseline_adapters.py`](test_native_baseline_adapters.py) | Native baseline settings, container ownership, observed verifier rewards, retained failure evidence, and startup/timeout attribution. |
| [`test_native_delivery.py`](test_native_delivery.py) | Checks real container large response and attach loss. |
| [`test_native_disabled_tools.py`](test_native_disabled_tools.py) | Checks native disabled tools refuse forced calls and preserve program. |
| [`test_native_review_regressions.py`](test_native_review_regressions.py) | Native bridge-to-store regressions covering Pi controls, attachments, DeepSeek capture, partial failures, and attributable token limits. |
| [`test_opencode_native_request.py`](test_opencode_native_request.py) | Checks native opencode transmits controls and isolates host state. |
| [`test_packaged_runtime_resources.py`](test_packaged_runtime_resources.py) | Checks packaged default and explicit override; skill bundle loads outside source directory. |
| [`test_perturbhd_runner.py`](test_perturbhd_runner.py) | Constructed Bio task execution, CLI/API persistence and rescoring, protected projections, continuous metrics, method identity, and explicit GWAS evidence. |
| [`test_pi_mcp_tools.py`](test_pi_mcp_tools.py) | Real Pi/MCP transport against deterministic local models across bridge, process, container, and isolated candidate sessions. |
| [`test_pr98_review_regressions.py`](test_pr98_review_regressions.py) | Offline regressions for strict runs, archived evidence, provider precedence, verifier replay, immutable rescoring, and shard logprob paths. |
| [`test_server_endpoint_recipe.py`](test_server_endpoint_recipe.py) | Local HTTP recipe acceptance, resume without duplicate requests, explicit endpoint/model binding, and rejection of invalid service URLs. |
| [`test_shared_main_contracts.py`](test_shared_main_contracts.py) | Cross-entry-point registry identity, lazy discovery, logprob accounting, shared statistics, legacy records, and explicit historical action methods. |
| [`test_verifier_replay.py`](test_verifier_replay.py) | Saved verifier identity, pre-verifier snapshots, shared environment ownership, Docker notices, and opt-in rootless Podman restoration. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/integration` in the qualified development environment.

Parent guide: [Test ownership](../README.md).
