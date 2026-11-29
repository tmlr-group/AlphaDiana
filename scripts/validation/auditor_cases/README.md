# Auditor acceptance cases

[prepare_auditor_acceptance.py](../prepare_auditor_acceptance.py) uses these
independent store implementations and controlled variants to prepare candidate
sources and an evaluator manifest. The manifest and ground-truth checks stay
with the evaluator.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`defects.py`](defects.py) | Evaluator-owned defect variants of the independent sharded store. |
| [`ground_truth.sh`](ground_truth.sh) | Compile and run evaluator-side store probes to establish the acceptance-case outcomes. |
| [`gt_cold_overwrite.cc`](gt_cold_overwrite.cc) | Evaluator-side C++ probe for cold-key overwrite behavior. |
| [`gt_rmw_concurrent.cc`](gt_rmw_concurrent.cc) | Evaluator-side C++ probe for concurrent read-modify-write behavior. |
| [`sharded.cc`](sharded.cc) | Independent sharded key/value-store candidate used by prepare_auditor_acceptance.py. |
| [`slab.cc`](slab.cc) | Independent slab-based key/value-store candidate used by prepare_auditor_acceptance.py. |

## Controlled-case preparation

- `sharded.cc` and `slab.cc` are independent candidates; `defects.py` constructs controlled defects for the acceptance suite.
- `ground_truth.sh` and the targeted C++ probes belong to the evaluator side. The subject receives neutral candidate IDs.
- Preparation emits candidate sources and a private manifest. It does not substitute a separate audit pipeline for Diana execution.

Parent guide: [Operator and migration validation](../README.md).
