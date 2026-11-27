# PerturbHD data contracts and preparation

Source and split metadata, public artifact contracts, reconstruction and
evaluator checks live here. The JSON child directory holds generated schemas for versioned metadata
and reports, not populated execution results.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`json/`](json/README.md) | Generated JSON Schemas for candidate indexes, evaluator bindings, and conformance reports. |
| [`conformance.py`](conformance.py) | Offline conformance of canonical Bio metrics against official PerturbHD artifacts. |
| [`contracts.py`](contracts.py) | Versioned public and trusted contracts for canonical PerturbHD units. |
| [`dataloader.py`](dataloader.py) | Load twelve label-free ranking tasks from one Ready PerturbHD freeze. |
| [`evaluator.py`](evaluator.py) | Bind a Ready PerturbHD task to the existing protected Bio grader. |
| [`evaluator_image.py`](evaluator_image.py) | Build and verify one digest-pinned protected PerturbHD evaluator image. |
| [`freeze.py`](freeze.py) | Final PerturbHD readiness decision and Ready-only handoff publication. |
| [`perturbhd.yaml`](perturbhd.yaml) | Ready-freeze loader profile; the caller must supply freeze_root before execution. |
| [`reconstruction.py`](reconstruction.py) | Representative raw-source reconstruction for the PerturbHD Gate B. |
| [`source_and_splits.py`](source_and_splits.py) | Verify PerturbHD sources and build split evidence from those attestations. |
| [`source_registry_v1.json`](source_registry_v1.json) | Pinned PerturbHD reconstruction source inventory and upstream revision. |
| [`split_generation.py`](split_generation.py) | Generate official GEARS split evidence with the owned, content-bound runner. |

## Domain contract and usage

- Follow source admission, split evidence, reconstruction/conformance, protected evaluator build, then Ready-only freeze handoff.
- Keep each stage receipt and source binding with its outputs. A schema or manifest alone does not establish conformance.

## Verification

Use [the affected capability tests](../../../../../../../../tests/unit/data_preprocess/bio/perturbhd/README.md).

Parent guide: [Bio data preparation](../README.md).
