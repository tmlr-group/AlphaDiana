# Operator workflows

Run these commands from the repository root. Source `scripts/activate.sh` when using the environment created by setup. `scripts/rock_env.sh` remains the shared ROCK environment entry point.

| Directory | Purpose | Starting point |
| --- | --- | --- |
| `../install/setup/` | Canonical environment and native dependency setup | `bash install/setup/quickstart.sh` |
| `validation/` | Preflight, smoke tests, and evaluator audits | `python scripts/validation/validate_api_matrix.py --help` |

Setup continues to store local environment state in `scripts/.alphadiana_env` and `scripts/.rock_ports.env`. Runtime analysis implementation belongs to `alphadiana/analysis/`; canonical setup lives in `install/`. Validation lives here.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`validation/`](validation/README.md) | Operator and migration validation |
| [`activate.sh`](activate.sh) | Source the developer environment recorded in scripts/.alphadiana_env. |
| [`evaluate_evox_program.py`](evaluate_evox_program.py) | Evaluate an existing Python submission through Diana, without any model call. |
| [`fetch_artifacts.py`](fetch_artifacts.py) | Fetch approved independent wheels from inert OCI carriers or an offline bundle. |
| [`pi_training_capture.py`](pi_training_capture.py) | Collect a native-token Pi SFT/GRPO batch from a public task JSON file. |
| [`prepare_source_wheels.py`](prepare_source_wheels.py) | Select approved provider wheels for an editable Diana source install. |
| [`publish_artifacts.py`](publish_artifacts.py) | Build this repository's approved wheels and stage an artifact-only image. |
| [`rock_env.sh`](rock_env.sh) | Source recorded ROCK environment and port settings. |
| [`verify_biollm_batch.py`](verify_biollm_batch.py) | Compare Diana with fixed BioLLM batch evaluators on a saved embedding H5AD. |

## Selecting an operator command

- Artifact retrieval, source-wheel preparation, and publication have separate entry points and different side effects.
- `evaluate_evox_program.py` evaluates a saved candidate; `pi_training_capture.py` captures Pi evidence; `verify_biollm_batch.py` compares saved BioLLM outputs.
- Validation drivers live under `validation/`. Installation implementations live under `install/`.
- These repository operator scripts are separate from the installed Diana package. Run commands from a checkout and inspect `--help` before execution.

Parent guide: [AlphaDiana repository](../README.md).
