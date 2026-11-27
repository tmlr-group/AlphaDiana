# PerturbHD data contracts and preparation

Source and split metadata, public artifact contracts, reconstruction and
evaluator checks live here. The JSON child directory holds versioned metadata
and reported results.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`json/`](json/README.md) | These records describe the candidate index, evaluator binding and build, and conformance output. |
| [`conformance.py`](conformance.py) | Offline conformance of canonical Bio metrics against official PerturbHD artifacts. |
| [`contracts.py`](contracts.py) | Versioned public and trusted contracts for canonical PerturbHD units. |
| [`dataloader.py`](dataloader.py) | Load twelve label-free ranking tasks from one Ready PerturbHD freeze. |
| [`evaluator.py`](evaluator.py) | Bind a Ready PerturbHD task to the existing protected Bio grader. |
| [`evaluator_image.py`](evaluator_image.py) | Build and verify one digest-pinned protected PerturbHD evaluator image. |
| [`freeze.py`](freeze.py) | Final PerturbHD readiness decision and Ready-only handoff publication. |
| [`perturbhd.yaml`](perturbhd.yaml) | YAML configuration for perturbhd. |
| [`reconstruction.py`](reconstruction.py) | Representative raw-source reconstruction for the PerturbHD Gate B. |
| [`source_and_splits.py`](source_and_splits.py) | Verify PerturbHD sources and build split evidence from those attestations. |
| [`source_registry_v1.json`](source_registry_v1.json) | JSON resource with `entries`, `schema_version`, `upstream_revision` fields. |
| [`split_generation.py`](split_generation.py) | Generate official GEARS split evidence with the owned, content-bound runner. |

## Domain contract and usage

- Follow source admission, split evidence, reconstruction/conformance, protected evaluator build, then Ready-only freeze handoff.
- Keep each stage receipt and source binding with its outputs. A schema or manifest alone does not establish conformance.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Bio data preparation](../README.md).
