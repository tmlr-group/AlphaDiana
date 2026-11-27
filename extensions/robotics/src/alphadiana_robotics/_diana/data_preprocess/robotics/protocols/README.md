# Robotics task protocols

Dataset and track contracts define task metadata, inputs and saved evidence
for LIBERO, RoboCasa, RoboDojo and VLABench.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`libero.py`](libero.py) | Frozen LIBERO-family catalogs and prepared-task protocol rules. |
| [`robocasa.py`](robocasa.py) | Published RoboCasa campaign source identities. |
| [`robodojo_contracts.py`](robodojo_contracts.py) | Pinned RoboDojo panel identities; no simulator imports or task-state exposure. |
| [`robodojo_fast10.py`](robodojo_fast10.py) | The frozen RoboDojo Fast subset: group 1, five tasks, layouts 0 and 1. |
| [`robodojo_fast5x50.py`](robodojo_fast5x50.py) | DIAGNOSTIC ONLY: the five Fast tasks' complete official group-1 streams. |
| [`robodojo_memory.py`](robodojo_memory.py) | Four-task, 15-layout comparison with the harness Memory reproduction. |
| [`robodojo_official.py`](robodojo_official.py) | All 42 native tasks, with 50 rollout slots per published layout group. |
| [`robodojo_panel.py`](robodojo_panel.py) | CPU-only manifests identifying native source, layouts and support trajectories. |
| [`vlabench_contracts.py`](vlabench_contracts.py) | VLABench task and action contracts, importable without simulator dependencies. |
| [`vlabench_track.py`](vlabench_track.py) | Validate pinned VLABench track data without executing its registry. |

## Domain contract and usage

- CPU-only task/source rules define the prepared protocol.
- Official RoboDojo reporting remains separate from diagnostic Fast, Panel, and Memory selections.
- Use [the companion guide](../../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Robotics data preparation](../README.md).
