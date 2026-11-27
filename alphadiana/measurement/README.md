# Reference-free measurement

Diana owns the protected measurement contract, calibration manifests, HLE
dataset projection, judgment runtime, candidate Python sandbox, scoring, and
coverage reports. `contracts.py` is safe to import without a running evaluator.
The worker and `pi_extension.ts` are packaged resources of the same implementation.

Each judge reads its executed worker and extension resources once and owns those
strings. Child processes and containers execute that admitted source. Dispatch
does not scan package files. `runtime_policy_digest` uses the explicit
`owned-resources-v2` policy and those resources; prior judgment identities remain
historical records rather than being relabeled with the new policy.
Hebe owns its separate adaptation from these judgments into improvement observations.

Persisted `alphahebe.*` schema identifiers and sandbox cleanup labels intentionally
retain their historical values. Relocating Python modules does not change the
measurement protocol, validity rules, or historical record interpretation.

The AlphaCore CLI provides `alpha-measure-build`, `alpha-measure-evaluate`,
and `alpha-measure-calibrate`. It delegates to the versioned
`alphadiana.measurement.commands` provider. AlphaDiana owns dataset
construction, measurement, and validity rules. Install the compatible
AlphaCore CLI wheel to use these commands.

Tests use constructed examples and local fixture servers. Real Pi and container
checks require an explicitly pinned `ALPHAHEBE_MEASUREMENT_IMAGE`; fixture passes
do not establish live-model calibration or protected-tool container support.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_direct_worker.py`](_direct_worker.py) | Private subprocess boundary for a bounded, single direct model request. |
| [`batch.py`](batch.py) | Run a frozen calibration selection through both measurement arms. |
| [`calibration.py`](calibration.py) | Protected calibration manifest; never pass its labels to the judge. |
| [`commands.py`](commands.py) | File-oriented measurement provider operations without command parsers. |
| [`contracts.py`](contracts.py) | Provider-neutral contracts for reference-free measurement. |
| [`dataset.py`](dataset.py) | Evaluator-owned HLE-Verified sample selection and labeling. |
| [`evaluation.py`](evaluation.py) | Protected aggregate evaluation for reference-free measurement judgments. |
| [`observations.py`](observations.py) | Per-task observations recorded after scoring, isolated from authoritative results. |
| [`pi_extension.ts`](pi_extension.ts) | Source for pi extension; invoked by the adjacent runtime or build recipe. |
| [`registry.py`](registry.py) | Metric registrations owned by this capability; no workflow imports. |
| [`restricted_python.py`](restricted_python.py) | Entrypoint for the evaluator-owned no-network Python tool container. |
| [`runtime.py`](runtime.py) | Frozen Pi/direct measurement, reusing Diana's native harness and result store. |
| [`sandbox.py`](sandbox.py) | Evaluator-owned restricted Python execution for measurement tools. |
| [`scorer.py`](scorer.py) | Evaluator-owned Diana scorer that runs a reference-free measurement agent. |

## Observation versus analysis

- Execution-time observations are recorded alongside the actual attempt. Offline analyses consume that retained evidence later.
- Keep metric registration with this capability, and preserve absent/unknown usage rather than inventing zero measurements.
- Probability decoding is shared through `results/logprobs.py`; do not create an independent conversion policy.

## Verification

Use [tests for this capability](../../tests/unit/measurement/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Package ownership](../README.md).
