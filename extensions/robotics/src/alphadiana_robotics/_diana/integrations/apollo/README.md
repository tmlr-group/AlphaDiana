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

## Domain contract and usage

- `robotics.py` is the supported facade; `_robotics/` owns configuration, orchestration, evidence, worker lifecycle, scoring, and summaries.
- Sibling recipe builders, `robotics_slots.py`, `robotics_gate.py`, and `robodojo_layouts.py` own recipes, slots, provenance admission, and layout cursors.
- Served Apollo episodes, direct VLA, and Robot Pi remain explicit profiles with their declared prerequisites.

## Verification

Use [the affected capability tests](../../../../../../../tests/unit/integrations/README.md).

Parent guide: [Apollo-facing extension modules](../README.md).
