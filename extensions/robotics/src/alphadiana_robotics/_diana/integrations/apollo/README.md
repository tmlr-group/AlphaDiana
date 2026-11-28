# Published Apollo robotics entry points

Runtime implementations live in [harness/apollo/robotics](../../harness/apollo/robotics/README.md).
Episode scorers live in [scorer/robotics.py](../../scorer/robotics.py).
Saved summaries live in [results/inspection/robotics.py](../../results/inspection/robotics.py).

| Entry | Supported responsibility |
| --- | --- |
| [robotics.py](robotics.py) | Published agent, scorer and summary facade, including existing late patch hooks. |
| [robot_pi.py](../../harness/apollo/robotics/robot_pi.py) | Published Pi module and command, forwarded to the harness implementation. |
| [direct_vla.py](../../harness/apollo/robotics/direct_vla.py) | Published Direct VLA module identity, forwarded to the harness implementation. |
| [robotics_worker.py](../../harness/apollo/robotics/worker.py) | Published worker module and command, forwarded to the canonical child entry point. |
| [robodojo_fast10.py](robodojo_fast10.py) | Generate frozen official-method experiment recipes. |
| [robodojo_fast10_general.py](robodojo_fast10_general.py) | Generate matched general-baseline recipes. |
| [general_baselines/](general_baselines/README.md) | Packaged recipe inputs consumed by the general-baseline builder. |

Built-in registration imports harnesses and scorers separately. This facade
combines them only when a caller explicitly requests the published import.
Use the [robotics guide](../../../../../docs/benchmarks/robotics.md) for runtime
prerequisites and the [integration tests](../../../../../../../tests/unit/integrations/README.md)
for facade, lifecycle and provenance checks.

Parent guide: [Apollo integration compatibility](../README.md).
