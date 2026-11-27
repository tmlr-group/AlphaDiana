# Robotics data preparation

Dataset-specific commands produce the task catalogs and frozen snapshots used
by robotics evaluation. Upstream sources and track protocols have their own
references.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_prepare_libero/`](_prepare_libero/README.md) | Read catalog data from the source checkout and convert it into task rows with provenance for the parent entry point. |
| [`protocols/`](protocols/README.md) | Dataset and track contracts define task metadata, inputs and saved evidence for LIBERO, RoboCasa, RoboDojo and VLABench. |
| [`snapshots/`](snapshots/README.md) | `robocasa365_target50.jsonl` contains the 50 official task identities and registry horizons. |
| [`generate_libero_catalog.py`](generate_libero_catalog.py) | Regenerate harness task catalogs from explicit clean simulator checkouts. |
| [`generate_robocasa_snapshot.py`](generate_robocasa_snapshot.py) | Export the official target50 task catalog without importing any simulator. |
| [`prepare_libero.py`](prepare_libero.py) | Prepare canonical LIBERO task metadata from the packaged harness catalog. |
| [`prepare_liberopro.py`](prepare_liberopro.py) | Prepare harness-backed LIBERO-Pro rows from pinned published assets. |
| [`prepare_robocasa.py`](prepare_robocasa.py) | Prepare official RoboCasa target50 tasks without constructing simulator scenes. |
| [`prepare_robodojo.py`](prepare_robodojo.py) | Prepare pinned RoboDojo diagnostic panels or the explicit official task set. |
| [`prepare_vlabench.py`](prepare_vlabench.py) | Prepare the pinned VLABench track-1 catalog without importing its simulator. |
| [`sources.py`](sources.py) | Resolve preparation sources using Core and the Diana checkout default. |
| [`UPSTREAM.md`](UPSTREAM.md) | Each benchmark under this package records its own upstream pins, license boundary, and asset story below. |

## Domain contract and usage

- Dataset preparers and `sources.py` resolve declared source checkouts and create canonical task catalogs.
- Use `UPSTREAM.md` for provenance and `snapshots/` for catalog authority.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robot dataset preparation](../README.md).
