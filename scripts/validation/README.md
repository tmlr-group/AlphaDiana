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
