# Reference-free measurement

Diana owns the protected measurement contract, calibration manifests, HLE
dataset projection, judgment runtime, candidate Python sandbox, scoring, and
coverage reports. `contracts.py` is safe to import without a running evaluator.
The worker and `pi_extension.ts` are packaged resources of the same implementation.

Each judge reads its executed worker and extension resources once and owns those
strings. Child processes and containers execute that admitted source. Dispatch
does not scan package files. `runtime_policy_digest` uses the explicit
`owned-resources-v2` policy and those resources; prior judgment identities remain
historical records rather than being relabeled with the new policy.
Hebe owns its separate adaptation from these judgments into improvement observations.

Persisted `alphahebe.*` schema identifiers and sandbox cleanup labels intentionally
retain their historical values. Relocating Python modules does not change the
measurement protocol, validity rules, or historical record interpretation.

The `data_cli`, `evaluation_cli`, and module entry point preserve the existing
invocation behavior during the coordinated move to the Core interaction layer.
The domain APIs remain `build_hle_evaluation_dataset`, `evaluate_measurements`,
`write_evaluation_report`, and `run_calibration`; these functions own validation
and measurement policy regardless of the command parser's eventual home.

Tests use constructed examples and local fixture servers. Real Pi and container
checks require an explicitly pinned `ALPHAHEBE_MEASUREMENT_IMAGE`; fixture passes
do not establish live-model calibration or protected-tool container support.
