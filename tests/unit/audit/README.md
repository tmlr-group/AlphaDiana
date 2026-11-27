# Auditor tests

These tests cover Auditor configuration, evidence decisions, verifier behavior,
runner integration and the SkySynth KVStore benchmark and scorer.
[fixtures/](fixtures/README.md) contains the controlled CPU probe.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`fixtures/`](fixtures/README.md) | delete_probe.cc checks key deletion and read behavior in the controlled CPU smoke test in test_cpu_fixture.py. |
| [`test_acceptance_cases.py`](test_acceptance_cases.py) | Checks every case has one neutral task id; defects change only their declared sites. |
| [`test_config.py`](test_config.py) | Checks yaml audit opt in is retained; omitted audit is disabled. |
| [`test_cpu_fixture.py`](test_cpu_fixture.py) | Checks fixture replaces only the delete method and does not touch reference; fixture refuses a changed upstream method shape. |
| [`test_disabled_campaign.py`](test_disabled_campaign.py) | Checks disabled audit preserves frozen campaign identity; enabled audit refuses frozen campaign before writing. |
| [`test_evidence.py`](test_evidence.py) | Checks confirmation requires actual candidate probe; execution failure or passing probe is not a violation. |
| [`test_kvstore.py`](test_kvstore.py) | Checks only a completed assertion failure is a test verdict; validation keeps three subject receipts separate from upstream verdict. |
| [`test_reporting.py`](test_reporting.py) | Checks audit summary preserves failure outcomes; single rollout surfaces audit separately from original score. |
| [`test_runner.py`](test_runner.py) | Checks runner dispatches only when opted in; incomplete audit fails strict report but keeps original score. |
| [`test_scorer.py`](test_scorer.py) | Checks original score uses only selected tests; missing candidate is not a passing score. |
| [`test_stage.py`](test_stage.py) | Checks repair rescores new digest and runs fresh audit; budget exhaustion keeps probe and never repairs without confirmation. |
| [`test_task.py`](test_task.py) | Checks public task excludes reference and verifier paths; invalid initial test selection rejected. |
| [`test_upstream_protocol.py`](test_upstream_protocol.py) | Checks real pinned wrapper protocol. |
| [`test_verification.py`](test_verification.py) | Checks each subject uses separate read only container; changed task input refused before execution. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/audit` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
