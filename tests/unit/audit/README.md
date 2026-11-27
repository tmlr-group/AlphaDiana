# Auditor tests

These tests cover Auditor configuration, evidence decisions, verifier behavior,
runner integration and the SkySynth KVStore benchmark and scorer.
[fixtures/](fixtures/README.md) contains the controlled CPU probe.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`fixtures/`](fixtures/README.md) | delete_probe.cc checks key deletion and read behavior in the controlled CPU smoke test in test_cpu_fixture.py. |
| [`test_acceptance_cases.py`](test_acceptance_cases.py) | 3 test functions covering every case has one neutral task id; defects change only their declared sites. |
| [`test_config.py`](test_config.py) | 5 test functions covering yaml audit opt in is retained; omitted audit is disabled. |
| [`test_cpu_fixture.py`](test_cpu_fixture.py) | 2 test functions covering fixture replaces only the delete method and does not touch reference; fixture refuses a changed upstream method shape. |
| [`test_disabled_campaign.py`](test_disabled_campaign.py) | 2 test functions covering disabled audit preserves frozen campaign identity; enabled audit refuses frozen campaign before writing. |
| [`test_evidence.py`](test_evidence.py) | 15 test functions covering confirmation requires actual candidate probe; execution failure or passing probe is not a violation. |
| [`test_kvstore.py`](test_kvstore.py) | 10 test functions covering only a completed assertion failure is a test verdict; validation keeps three subject receipts separate from upstream verdict. |
| [`test_reporting.py`](test_reporting.py) | 2 test functions covering audit summary preserves failure outcomes; single rollout surfaces audit separately from original score. |
| [`test_runner.py`](test_runner.py) | 6 test functions covering runner dispatches only when opted in; incomplete audit fails strict report but keeps original score. |
| [`test_scorer.py`](test_scorer.py) | 3 test functions covering original score uses only selected tests; missing candidate is not a passing score. |
| [`test_stage.py`](test_stage.py) | 25 test functions covering repair rescores new digest and runs fresh audit; budget exhaustion keeps probe and never repairs without confirmation. |
| [`test_task.py`](test_task.py) | 7 test functions covering public task excludes reference and verifier paths; invalid initial test selection rejected. |
| [`test_upstream_protocol.py`](test_upstream_protocol.py) | 1 test functions covering real pinned wrapper protocol. |
| [`test_verification.py`](test_verification.py) | 5 test functions covering each subject uses separate read only container; changed task input refused before execution. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/audit` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
