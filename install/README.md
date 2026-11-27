# Installation workflows

| Entry | Profile |
| --- | --- |
| `develop.sh` | Existing Conda developer setup, optional first-party extras and editable current checkout |
| `setup/quickstart.sh` | Guided local setup |
| `setup/setup_alphadiana_rock.sh` | Optional ROCK environment and runtime preparation |
| `setup/system_wheels.sh` | Select first-party wheels from an explicit approved combination for source installs |
| `setup/find_rock_ports.py`, `cleanup_rock_ports.sh`, `run_rock_admin_local.py` | Explicit ROCK operator helpers |
| `setup/security_guard.py`, `start_openclaw.sh`, `start_zeroclaw.sh` | Existing native service preparation and checks |

Set the bundle or manifest and registry described in the
[installation guide](../docs/getting-started/installation.md#optional-rock-service-installation).
Run from the repository root: `bash install/develop.sh`. `install/develop.sh` and
`install/setup/*` are the canonical implementations of these workflows. Environment state remains
in `scripts/.alphadiana_env` and `scripts/.rock_ports.env`; activation remains
`scripts/activate.sh` and `scripts/rock_env.sh`.

The developer installer intentionally installs the current checkout editable.
Release/server acceptance instead installs hash-verified offline wheels into a
fresh isolated environment, without editable packages or sibling `PYTHONPATH`.
Follow the [candidate wheel installation guide](../docs/getting-started/installation.md#create-a-clean-environment); approved bundle retrieval remains a separate maintainer input. Select the intended runtime profile before starting its containers or services.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`setup/`](setup/README.md) | Setup commands prepare local dependencies and services, run security checks and manage ROCK port allocation. |
| [`develop.sh`](develop.sh) | Canonical Conda/editable-checkout developer installer and first-party dependency selection. |

## Canonical installer ownership

- `develop.sh` and `setup/` contain the canonical installer implementations. Run them from the repository root.
- The developer route installs the checkout editable. Release acceptance installs verified wheels into a fresh isolated environment.
- Local state is recorded in `scripts/.alphadiana_env` and `scripts/.rock_ports.env`; activation stays in `scripts/`.
- Inspect the selected profile before running: installers can create environments, install dependencies, allocate ports, and start selected services.

Parent guide: [AlphaDiana repository](../README.md).
