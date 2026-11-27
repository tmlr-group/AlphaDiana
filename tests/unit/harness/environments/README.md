# Environment lifecycle tests

Check workspace ownership, runtime cleanup, file capture and supported process
or container boundaries.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_agent_runtime_remote_cleanup.py`](test_agent_runtime_remote_cleanup.py) | Checks remote cleanup removes container without local proc; remote cleanup preserves transport failure. |
| [`test_agent_runtime_workspace.py`](test_agent_runtime_workspace.py) | Checks workspace is created before agent install and launch; real pinned image gets missing workspace. |
| [`test_container_file_capture.py`](test_container_file_capture.py) | Checks large snapshot uses file transport and cleans temporary copy; incomplete or nonregular copy is rejected. |
| [`test_linux_sandbox.py`](test_linux_sandbox.py) | Checks python science and private authority canaries; node threads work but processes network and host reads do not. |
| [`test_native_cleanup_runtime.py`](test_native_cleanup_runtime.py) | Checks terminal runtime removes owned container after bootstrap failure; real orphan cleanup preserves other executions. |
| [`test_native_program.py`](test_native_program.py) | Candidate-only isolation, JSON RPC, bounded resources, failure attribution, admitted identities, exact process cleanup, and runner teardown. |
| [`test_openclaw_pool_lifecycle.py`](test_openclaw_pool_lifecycle.py) | OpenClaw task isolation, gateway capacity, startup failures, cancellation, uncertain shutdown, and Runner drain ordering. |
| [`test_rock.py`](test_rock.py) | Checks rock session reads sdk response content; rock stops owned sandbox when bash session setup fails. |
| [`test_tb2_official_tooling.py`](test_tb2_official_tooling.py) | Checks verifier executes official script without replacing tools; docker task forwards reachable dependency proxy. |
| [`test_tb2_podman_network.py`](test_tb2_podman_network.py) | Checks omitted network selects connected server before container; explicit policy is preserved without default probe. |
| [`test_tb2_verifier_bootstrap.py`](test_tb2_verifier_bootstrap.py) | Checks saved bootstrap zero is not a valid score; runtime keeps dependency failure separate from test failure. |
| [`test_tb2_workspace_commands.py`](test_tb2_workspace_commands.py) | Checks podman workspace command outside checkout. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/harness/environments` in the qualified development environment.

Parent guide: [Harness runtime tests](../README.md).
