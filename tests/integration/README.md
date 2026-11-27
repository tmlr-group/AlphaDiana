# Cross-component tests

Exercise CLI, provider, runtime, evaluator and persistence boundaries
together. Fixture directories contain saved inputs for reproducible cases.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`fixtures/`](fixtures/README.md) | The frozen Issue 139 result records supply historical inputs for migration and saved-output checks. |
| [`test_acceptance_completion_order.py`](test_acceptance_completion_order.py) | 2 test functions covering concurrent completion preserves task sample coverage; matrix rejects extra persisted attempts. |
| [`test_acceptance_manifest.py`](test_acceptance_manifest.py) | 4 test functions covering manifest covers all required combinations; fixture detects changed inputs before execution. |
| [`test_ale_native_macos.py`](test_ale_native_macos.py) | 4 test functions covering official example tester visualizer exact parity; real candidate failures and cleanup. |
| [`test_analysis_shutdown.py`](test_analysis_shutdown.py) | 2 test functions covering exited child permission race requires missing group; live child permission error remains visible. |
| [`test_apollo_direct_vla_robodojo.py`](test_apollo_direct_vla_robodojo.py) | 1 test functions covering official exclusion is distinct from failure and runtime error. |
| [`test_apollo_direct_vla_runner.py`](test_apollo_direct_vla_runner.py) | 1 test functions covering interrupted third case keeps verified outcomes visible. |
| [`test_bio_kg_pi.py`](test_bio_kg_pi.py) | 2 test functions covering kg generated configuration binds candidate values; real pi calls kg and reads the returned evidence. |
| [`test_bio_pi_evaluation.py`](test_bio_pi_evaluation.py) | 14 test functions covering manifest grants reach only the public projection; duplicate manifest grants are rejected. |
| [`test_cli_analysis.py`](test_cli_analysis.py) | 5 test functions covering analyzer json matches api without enabling judge; analyzer comparison exports same report as api. |
| [`test_cli_run.py`](test_cli_run.py) | 2 test functions covering run reaches config validation; run routes rock preflight. |
| [`test_dashboard_analysis.py`](test_dashboard_analysis.py) | 8 test functions covering http analysis matches python and downloads; invalid requests have no side effects. |
| [`test_direct_vla_batch_protocol.py`](test_direct_vla_batch_protocol.py) | 1 test functions covering batch produces protocol fields diana scores. |
| [`test_direct_vla_docs.py`](test_direct_vla_docs.py) | 2 test functions covering direct vla example validates through the public entry point; both examples reference the recipe. |
| [`test_direct_vla_runner.py`](test_direct_vla_runner.py) | 9 test functions covering direct vla real runner retains native outcome and original sidecars; worker failures preserve evidence without false measured zero. |
| [`test_domain_ownership.py`](test_domain_ownership.py) | 5 test functions covering setting precedence preserves empty placeholder policy; swe environment restores nested and exceptional context. |
| [`test_evox_runner.py`](test_evox_runner.py) | 9 test functions covering all entries preserve public boundary original scoring and cleanup; serial requirement is enforced before agent setup. |
| [`test_installation_entrypoints.py`](test_installation_entrypoints.py) | 8 test functions covering installer selects verified components; invalid artifacts fail before install. |
| [`test_issue139_frozen_results.py`](test_issue139_frozen_results.py) | 1 test functions covering historical result views match frozen main without rewriting evidence. |
| [`test_layer_boundaries.py`](test_layer_boundaries.py) | 3 test functions covering dataset and scorer discovery does not import agents; benchmark and harness imports cross only the task contract. |
| [`test_layout_compatibility.py`](test_layout_compatibility.py) | 8 test functions covering public analysis entry uses canonical pipeline; results and measurement imports do not load plotting or clustering. |
| [`test_main_review_regressions.py`](test_main_review_regressions.py) | 5 test functions covering default and float sidecars preserve candidates; stream deadline covers entire request. |
| [`test_math_optimization_container.py`](test_math_optimization_container.py) | 1 test functions covering exported pack verification scoring and replay. |
| [`test_native_baseline_adapters.py`](test_native_baseline_adapters.py) | 19 test functions covering tb2 docker build uses local identity as a valid from reference; harbor requires binary observed reward. |
| [`test_native_delivery.py`](test_native_delivery.py) | 1 test functions covering real container large response and attach loss. |
| [`test_native_disabled_tools.py`](test_native_disabled_tools.py) | 1 test functions covering native disabled tools refuse forced calls and preserve program. |
| [`test_native_review_regressions.py`](test_native_review_regressions.py) | 11 test functions covering callback failure rejects successful model answer; pi thinking survives result and trace persistence. |
| [`test_opencode_native_request.py`](test_opencode_native_request.py) | 1 test functions covering native opencode transmits controls and isolates host state. |
| [`test_packaged_runtime_resources.py`](test_packaged_runtime_resources.py) | 2 test functions covering packaged default and explicit override; skill bundle loads outside source directory. |
| [`test_perturbhd_runner.py`](test_perturbhd_runner.py) | 21 test functions covering same task and native metric for both methods; python api persists reopens rescores and reports without labels. |
| [`test_pi_mcp_tools.py`](test_pi_mcp_tools.py) | 7 test functions covering single cell tool direct parity and grants; real pi single cell tools match direct call. |
| [`test_pr98_review_regressions.py`](test_pr98_review_regressions.py) | 11 test functions covering strict python run rejects partial failure; saved attempt keeps its trace after a rerun. |
| [`test_server_endpoint_recipe.py`](test_server_endpoint_recipe.py) | 7 test functions covering real http fixture one call correct score and no resume call; wrong actual answer fails despite valid scored record. |
| [`test_shared_main_contracts.py`](test_shared_main_contracts.py) | 8 test functions covering registry identity keywords and replacement; fresh process discovery isolated families and optional imports. |
| [`test_verifier_replay.py`](test_verifier_replay.py) | 7 test functions covering verifier digest detects changes; real restoration without solver. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/integration` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
