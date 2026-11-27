# Environment lifecycle tests

Check workspace ownership, runtime cleanup, file capture and supported process
or container boundaries.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_agent_runtime_remote_cleanup.py`](test_agent_runtime_remote_cleanup.py) | 8 test functions covering remote cleanup removes container without local proc; remote cleanup preserves transport failure. |
| [`test_agent_runtime_workspace.py`](test_agent_runtime_workspace.py) | 2 test functions covering workspace is created before agent install and launch; real pinned image gets missing workspace. |
| [`test_container_file_capture.py`](test_container_file_capture.py) | 5 test functions covering large snapshot uses file transport and cleans temporary copy; incomplete or nonregular copy is rejected. |
| [`test_linux_sandbox.py`](test_linux_sandbox.py) | 7 test functions covering python science and private authority canaries; node threads work but processes network and host reads do not. |
| [`test_native_cleanup_runtime.py`](test_native_cleanup_runtime.py) | 5 test functions covering terminal runtime removes owned container after bootstrap failure; real orphan cleanup preserves other executions. |
| [`test_native_program.py`](test_native_program.py) | 44 test functions covering public api exports the single runtime implementation; missing pth directory is ignored without granting source paths. |
| [`test_openclaw_pool_lifecycle.py`](test_openclaw_pool_lifecycle.py) | 10 test functions covering task isolation reuse and final cleanup; tainted response is saved as failure before scoring. |
| [`test_rock.py`](test_rock.py) | 4 test functions covering rock session reads sdk response content; rock stops owned sandbox when bash session setup fails. |
| [`test_tb2_official_tooling.py`](test_tb2_official_tooling.py) | 3 test functions covering verifier executes official script without replacing tools; docker task forwards reachable dependency proxy. |
| [`test_tb2_podman_network.py`](test_tb2_podman_network.py) | 4 test functions covering omitted network selects connected server before container; explicit policy is preserved without default probe. |
| [`test_tb2_verifier_bootstrap.py`](test_tb2_verifier_bootstrap.py) | 6 test functions covering saved bootstrap zero is not a valid score; runtime keeps dependency failure separate from test failure. |
| [`test_tb2_workspace_commands.py`](test_tb2_workspace_commands.py) | 1 test functions covering podman workspace command outside checkout. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/harness/environments` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Harness runtime tests](../README.md).
