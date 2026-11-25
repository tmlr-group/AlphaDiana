# Operator workflows

Run these commands from the repository root. Source `scripts/activate.sh` when using the environment created by setup. `scripts/rock_env.sh` remains the shared ROCK environment entry point.

| Directory | Purpose | Starting point |
| --- | --- | --- |
| `../install/setup/` | Canonical environment and native dependency setup | `bash install/setup/quickstart.sh` |
| `validation/` | Preflight, smoke tests, and evaluator audits | `python scripts/validation/validate_api_matrix.py --help` |

Setup continues to store local environment state in `scripts/.alphadiana_env` and `scripts/.rock_ports.env`. Runtime analysis implementation belongs to `alphadiana/analysis/`; `setup/` contains compatibility launchers; canonical setup lives in `install/`. Validation lives here.
