# Environment setup utilities

Setup commands prepare local dependencies and services, run security checks
and manage ROCK port allocation.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`cleanup_rock_ports.sh`](cleanup_rock_ports.sh) | Inspect and clean local ROCK service port ownership for the selected setup. |
| [`find_rock_ports.py`](find_rock_ports.py) | Detect available local ports for ROCK services and print shell exports. |
| [`quickstart.sh`](quickstart.sh) | Guided environment setup; can install dependencies and start selected services. |
| [`run_rock_admin_local.py`](run_rock_admin_local.py) | Start the local ROCK admin service using the selected environment and configured ports. |
| [`security_guard.py`](security_guard.py) | Preflight checks and an optional security daemon for the local Diana/ROCK services. |
| [`setup_alphadiana_rock.sh`](setup_alphadiana_rock.sh) | Canonical ROCK runtime and environment preparation. |
| [`start_openclaw.sh`](start_openclaw.sh) | Launch the selected local OpenClaw service with its declared environment and security checks. |
| [`start_zeroclaw.sh`](start_zeroclaw.sh) | Launch the selected local ZeroClaw service with its declared environment and security checks. |
| [`system_wheels.sh`](system_wheels.sh) | Sourceable shell functions for selection of existing approved provider wheels, hash checks, and source-install constraints. |

## Operator entry points and side effects

- `quickstart.sh` guides setup; `setup_alphadiana_rock.sh` prepares the optional ROCK runtime.
- `system_wheels.sh` is sourced to define shell functions. Its approved-combination input determines first-party dependency selection.
- Port discovery, cleanup, ROCK admin, and native-service launch helpers operate on real local resources. Check their arguments before invocation.
- Keep installation scripts here and environment activation in `scripts/`; there is no `scripts/setup/` implementation.

Parent guide: [Installation workflows](../README.md).
