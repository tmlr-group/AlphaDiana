# Apollo robotics runtime

This package runs manifest-bound Apollo robotics episodes for Diana. It owns
worker startup, GPU and port leases, cancellation, evidence collection and
reportable-run admission. Apollo owns simulator execution and native outcomes.

| File | Responsibility |
| --- | --- |
| [agent.py](agent.py) | Register agent, direct-policy and replay drivers; retain partial evidence and release runtime resources. |
| [robot_pi.py](robot_pi.py) | Run Diana's Pi baseline against Apollo's served robot tools. |
| [direct_vla.py](direct_vla.py) | Delegate a configured Direct VLA batch to Apollo and preserve verified outcomes. |
| [config.py](config.py) | Validate episode configuration and replacement-attempt policy before dispatch. |
| [worker.py](worker.py) | Isolated child entry point for episode execution and resolved recipe checks. |
| [lifecycle.py](lifecycle.py) | Own child shutdown, process evidence and failure projection. |
| [evidence.py](evidence.py) | Bind native outcomes to the scheduled case, driver and episode. |
| [gate.py](gate.py) | Admit reportable runs using host, recipe and source provenance. |
| [slots.py](slots.py) | Lease host-wide GPU seats and ports; quarantine unclean workers. |
| [layouts.py](layouts.py) | Coordinate official RoboDojo layout cursors across episodes. |

The [Apollo episode scorer](../../../scorer/robotics.py) consumes verified
native evidence. [Saved summaries](../../../results/inspection/robotics.py)
compute populations and outcomes without loading this runtime.
[Published integration imports](../../../integrations/apollo/README.md) retain
object identity and the existing late facade hooks.

From the repository root, run:

```sh
python -m pytest -q tests/unit/integrations tests/unit/scorer/test_robotics_registration.py
python -m alphadiana.harness.apollo.robotics.worker --help
python -m alphadiana.harness.apollo.robotics.robot_pi --help
```

These tests use constructed episodes. Real simulator runs require the pinned
Apollo/Core installations, data, images, host admission and explicit resources.
Configuration keys, episode deadlines, schemas and cleanup policy are unchanged.

Parent guide: [Apollo harness additions](../README.md).
