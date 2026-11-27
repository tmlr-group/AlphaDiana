# External adapter tests

Check how Apollo results and robotics evaluation requests map onto Diana
interfaces.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_apollo_direct_vla.py`](test_apollo_direct_vla.py) | 6 test functions covering late batch failure keeps verified outcomes and run identity; worker crash without error payload reads the durable batch. |
| [`test_apollo_robot_pi.py`](test_apollo_robot_pi.py) | 27 test functions covering pi sees only the public instruction and generic tools; both modes serve identical robot tools. |
| [`test_apollo_robotics.py`](test_apollo_robotics.py) | 14 test functions covering only protocol inputs cross worker boundary; wrong plan identity is refused. |
| [`test_apollo_robotics_layout.py`](test_apollo_robotics_layout.py) | 4 test functions covering robotics facade reexports split implementations; internal robotics package is strict acyclic dag. |
| [`test_robodojo_concurrency.py`](test_robodojo_concurrency.py) | 62 test functions covering slots fill one gpu before the next with distinct ports; invalid slot settings are refused. |
| [`test_robodojo_evaluation.py`](test_robodojo_evaluation.py) | 12 test functions covering real preparation and apollo planning are paired; wrong native plan is refused. |
| [`test_robodojo_fast10_general.py`](test_robodojo_fast10_general.py) | 5 test functions covering one recipe set and one experiment per mode; each recipe plans its frozen case under the fast clock. |
| [`test_robodojo_general_baselines.py`](test_robodojo_general_baselines.py) | 5 test functions covering every baseline recipe is tested; baseline differs from the default only in tools and prompt. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/integrations` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
