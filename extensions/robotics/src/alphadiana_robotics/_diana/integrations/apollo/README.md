# Apollo robotics providers

[Robotics agent and scorers](robotics.py) consume Apollo episodes. [Robot Pi](robot_pi.py) connects a served episode to Pi.
[`general_baselines/`](general_baselines/) holds the Apollo method recipes of the general
RoboDojo baselines ([guide](../../../../../docs/benchmarks/robotics-general-baselines.md)).

## Module map

- [`robotics.py`](robotics.py): thin stable facade re-exporting Apollo robotics agents, scorers, config validation, evidence readback, and summaries.
- [`_robotics/`](_robotics/README.md): private implementation package (`config.py`, `evidence.py`, `worker.py`, `agent.py`, `scoring.py`, `summary.py`).
- [`robotics_worker.py`](robotics_worker.py): standalone child-process episode runner and recipe check CLI.
- [`robotics_slots.py`](robotics_slots.py): host-wide GPU/port slot pool and quarantine ledger.
- [`robotics_gate.py`](robotics_gate.py): reportable-run provenance gate.
- [`robodojo_layouts.py`](robodojo_layouts.py): official RoboDojo layout stream cursor tracking.
- [`robot_pi.py`](robot_pi.py): served general-baseline Pi harness over `ApolloRoboticsAgent`.
- [`direct_vla.py`](direct_vla.py): direct VLA provider adapter.
- [`robodojo_fast10.py`](robodojo_fast10.py), [`robodojo_fast10_general.py`](robodojo_fast10_general.py): RoboDojo Fast10 recipe builders.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`_robotics/`](_robotics/README.md) | Private implementation modules backing the stable `robotics.py` facade. |
| [`general_baselines/`](general_baselines/README.md) | Diana-owned AlphaApollo method recipes for the RoboDojo general baselines (see General RoboDojo baselines): |
| [`direct_vla.py`](direct_vla.py) | Project Apollo's native batch execution into Diana's scored episode records. |
| [`robodojo_fast10.py`](robodojo_fast10.py) | Write one frozen Apollo recipe per Fast case and the Diana experiment using them. |
| [`robodojo_fast10_general.py`](robodojo_fast10_general.py) | Write the Fast-subset general baselines: ten served recipes and one experiment per mode. |
| [`robodojo_layouts.py`](robodojo_layouts.py) | Carry the native layout position between fresh Fast5×50 Direct VLA episodes. |
| [`robot_pi.py`](robot_pi.py) | General robot baselines: Diana's Pi drives a served Apollo robot episode. |
| [`robotics.py`](robotics.py) | Optional manifest-bound Apollo robot execution and native evidence scoring. |
| [`robotics_gate.py`](robotics_gate.py) | Refuse a reportable RoboDojo run unless its execution conditions are proven. |
| [`robotics_slots.py`](robotics_slots.py) | Exclusive GPU/port slots for concurrent Apollo RoboDojo episodes. |
| [`robotics_worker.py`](robotics_worker.py) | Execute one manifest-bound Apollo robot episode in an owned child process. |

## Domain contract and usage

- `robotics.py` is the supported facade. The private implementation owns recipes, GPU/port slots, provenance admission, and native layout cursors.
- Served Apollo episodes, direct VLA, and Robot Pi remain explicit profiles with their declared prerequisites.
- Use [the companion guide](../../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [robotics preparation tests](../../../../../../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Apollo-facing extension modules](../README.md).
