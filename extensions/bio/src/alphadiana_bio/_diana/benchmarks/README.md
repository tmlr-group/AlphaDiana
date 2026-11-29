# Bio benchmark providers

Start with [PerturbHD](perturbhd/README.md) and [GEARS](gears_perturb/README.md). [Shared contracts](bio/README.md) describe task and score artifacts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | The benchmark layer owns manifest validation, public task content, knowledge- graph records and candidate score artifacts. |
| [`gears_perturb/`](gears_perturb/README.md) | The benchmark adapter builds evaluation tasks from the configured data. |
| [`perturbhd/`](perturbhd/README.md) | The adapter exposes prepared PerturbHD tasks and connects candidate output to the benchmark scorer. |
| [`retrospective_perturbhd/`](retrospective_perturbhd/README.md) | Verify completed Apollo DB-on prediction seals against the explicitly retrospective, digest-bound four-cell archive. |

## Domain contract and usage

- Adapters register GEARS, PerturbHD and the explicitly retrospective protocol alongside the shared Bio task/artifact contracts.
- Keep public task construction separate from protected evaluator loading.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.

## Verification

Use [the affected capability tests](../../../../../../tests/integration/test_perturbhd_runner.py).

Parent guide: [Diana namespace additions](../README.md).
