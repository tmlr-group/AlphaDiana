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
`install/setup/*` forward to these canonical entries and preserve their original
arguments, exit status and sourceable shell functions. Environment state remains
in `scripts/.alphadiana_env` and `scripts/.rock_ports.env`; activation remains
`scripts/activate.sh` and `scripts/rock_env.sh`.

The developer installer intentionally installs the current checkout editable.
Release/server acceptance instead installs hash-verified offline wheels into a
fresh isolated environment, without editable packages or sibling `PYTHONPATH`.
Follow the [candidate wheel installation guide](../docs/getting-started/installation.md#create-a-clean-environment); approved bundle retrieval remains a separate maintainer input. This relocation does not grant
authorization to start containers, services or download model weights.
