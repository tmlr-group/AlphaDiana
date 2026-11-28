# Operator and migration validation

- To regenerate or check the YAML files at published experiment paths, use
  [`sync_experiment_configs.py`](sync_experiment_configs.py). See
  [Maintaining experiment YAML](../../configs/experiments/README.md#maintaining-experiment-yaml).
- To compare installed wheels, prepare the environments in
  [Run and record](../../docs/development/validation.md#run-and-record) and
  run [`compare_saved_runs.py`](compare_saved_runs.py). It invokes
  [`migration_scenarios.py`](migration_scenarios.py) for each installation.
- To validate a configured serving endpoint, use
  [`validate_server_endpoint.py`](validate_server_endpoint.py).
- For workload timing and throughput, see the
  [serving workload runner](serving_workload/README.md).

- For actual source/sdist/wheel document inventories and public relative links, use
  [`check_release_documents.py`](check_release_documents.py) with the
  [release selection guide](../../docs/development/release-documents.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`auditor_cases/`](auditor_cases/README.md) | prepare_auditor_acceptance.py uses these independent store implementations and controlled variants to prepare candidate sources and an evaluator manifest. |
| [`fixtures/`](fixtures/README.md) | The C++ DFS baseline provides a local submission for the ALE-Bench validation path. |
| [`serving_workload/`](serving_workload/README.md) | The driver submits a declared workload, observes server behavior and writes timing, throughput and test results. |
| [`analyze_smoke.py`](analyze_smoke.py) | Export persisted smoke evidence, optionally including real LLM annotations. |
| [`audit_podman_mmmu_pro_readiness.py`](audit_podman_mmmu_pro_readiness.py) | Audit MMMU-Pro Podman multimodal-readiness pilot artifacts. |
| [`audit_podman_scale_readiness.py`](audit_podman_scale_readiness.py) | Audit Podman scale-readiness pilot result artifacts. |
| [`audit_podman_terminal_bench2_readiness.py`](audit_podman_terminal_bench2_readiness.py) | Audit Terminal-Bench 2 Podman task-container readiness artifacts. |
| [`auditor_kvstore_cpu.py`](auditor_kvstore_cpu.py) | Controlled, model-free CPU smoke for the Auditor verification boundary. |
| [`check_extension_wheels.py`](check_extension_wheels.py) | Exercise clean Diana wheel installations and legacy extension entry points. |
| [`check_release_documents.py`](check_release_documents.py) | Audit document selection against real source, sdist and wheel artifacts. |
| [`compare_saved_runs.py`](compare_saved_runs.py) | Compare two installed Diana builds through the same observable operations. |
| [`migration_scenarios.py`](migration_scenarios.py) | Exercise Diana and Core entry points in one installed environment. |
| [`native_model_fixture.py`](native_model_fixture.py) | Compatibility entry for the installed deterministic native model fixture. |
| [`podman_vlm_image_preflight.py`](podman_vlm_image_preflight.py) | Preflight an OpenAI-compatible VLM from the Podman runtime context. |
| [`preflight_podman_terminal_bench2_readiness.py`](preflight_podman_terminal_bench2_readiness.py) | Preflight the Terminal-Bench 2 Podman readiness pilot. |
| [`prepare_auditor_acceptance.py`](prepare_auditor_acceptance.py) | Prepare evaluator-owned acceptance candidates, never probe answers. |
| [`prepare_smoke_matrix.py`](prepare_smoke_matrix.py) | Prepare three pinned tasks per reasoning benchmark for either provider. |
| [`run_podman_mmmu_pro_readiness.sh`](run_podman_mmmu_pro_readiness.sh) | Run the MMMU-Pro Podman multimodal-readiness matrix; see [MMMU-Pro](../../docs/benchmarks/mmmu-pro.md#podman-multimodal-readiness-helper). |
| [`run_podman_scale_readiness.sh`](run_podman_scale_readiness.sh) | Run the Podman scale-readiness matrix; see [Podman runtime readiness](../../docs/harnesses/podman-runtime-readiness.md). |
| [`run_podman_terminal_bench2_readiness.sh`](run_podman_terminal_bench2_readiness.sh) | Run the Terminal-Bench 2 Podman readiness stages; see [terminal-bench-2](../../docs/benchmarks/terminal-bench-2.md#podman-task-container-readiness). |
| [`sync_experiment_configs.py`](sync_experiment_configs.py) | Synchronize the published experiment YAML paths from configs/experiments. |
| [`validate_ale_evaluator.py`](validate_ale_evaluator.py) | Replay a trusted C++ candidate through the pinned official ALE public judge. |
| [`validate_api_matrix.py`](validate_api_matrix.py) | Execute explicit YAML cells through public APIs and retain every check receipt. |
| [`validate_skydiscover_evaluator.py`](validate_skydiscover_evaluator.py) | Smoke selected pinned SkyDiscover evaluators through Diana's adapter. |
| [`validate_server_endpoint.py`](validate_server_endpoint.py) | Bounded external-adapter direct/service acceptance against an admitted endpoint. |

## Choosing a validation driver

- Release audits inspect selected source/package artifacts. Config synchronization checks canonical recipes against historical copies.
- Endpoint, API-matrix, Auditor, and native-evaluator drivers can call services or launch execution. Read their prerequisites and budgets first.
- Saved-run migration and replay operate on declared input evidence. Preserve source identities and distinguish replay from fresh generation.
- Use `--help` on the selected driver, write output outside tracked source, and retain exact commands and outcomes with qualification evidence.

Parent guide: [Operator workflows](../README.md).
