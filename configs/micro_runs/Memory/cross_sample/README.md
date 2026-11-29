# Historical cross_sample configuration paths

This directory retains published YAML paths for compatibility. The
[canonical experiment guide](../../../experiments/micro_runs/Memory/cross_sample/README.md)
owns the method, prerequisites, comparison matrix, and runnable examples.

Edit recipes under `configs/experiments/micro_runs/Memory/cross_sample/`. Then run these commands from the repository root:

```bash
python scripts/validation/sync_experiment_configs.py --write
python scripts/validation/sync_experiment_configs.py --check
```

Only paths in `configs/legacy_experiment_paths.txt` are mirrored. New recipes
belong in the canonical directory. The sync check compares YAML bytes; it does
not execute a benchmark.
