# Auditor acceptance cases

[prepare_auditor_acceptance.py](../prepare_auditor_acceptance.py) uses these
independent store implementations and controlled variants to prepare candidate
sources and an evaluator manifest. The manifest and ground-truth checks stay
with the evaluator.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`defects.py`](defects.py) | Evaluator-owned defect variants of the independent sharded store. |
| [`ground_truth.sh`](ground_truth.sh) | Shell entry point for ground truth; inspect arguments and side effects before running. |
| [`gt_cold_overwrite.cc`](gt_cold_overwrite.cc) | Source for gt cold overwrite; invoked by the adjacent runtime or build recipe. |
| [`gt_rmw_concurrent.cc`](gt_rmw_concurrent.cc) | Source for gt rmw concurrent; invoked by the adjacent runtime or build recipe. |
| [`sharded.cc`](sharded.cc) | Source for sharded; invoked by the adjacent runtime or build recipe. |
| [`slab.cc`](slab.cc) | Source for slab; invoked by the adjacent runtime or build recipe. |

## Controlled-case preparation

- `sharded.cc` and `slab.cc` are independent candidates; `defects.py` constructs controlled defects for the acceptance suite.
- `ground_truth.sh` and the targeted C++ probes belong to the evaluator side. The subject receives neutral candidate IDs.
- Preparation emits candidate sources and a private manifest. It does not substitute a separate audit pipeline for Diana execution.

Parent guide: [Operator and migration validation](../README.md).
