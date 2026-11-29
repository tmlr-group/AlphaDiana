# Studio harness

This package owns the `studio_llm` subject and the generation admission used by
the research workspace. Core supplies the generation backend. Diana binds the
frozen Studio asset, budget and retained evidence.

| Module | Responsibility |
| --- | --- |
| [agent.py](agent.py) | Register `studio_llm`, validate the frozen run and return an AgentResponse. |
| [generation.py](generation.py) | Resolve connections, admit generation, enforce budgets and cancellation, and call Core. |
| [__init__.py](__init__.py) | Preserve the public StudioAgent import without loading the agent for generation-only consumers. |

Use `from alphadiana.harness.studio import StudioAgent` for the supported class.
Built-in composition imports `studio.agent`; workspace services import
`studio.generation`. Generation helpers do not import workspace orchestration.

Frozen experiments require one sample, zero retries and no in-place redo.
The adapter checks its source asset and existing run identity before execution.
Moving these files does not change those admission or cleanup rules.

## Verification

From the repository root, run:

```bash
python -m pytest -q tests/unit/services/research tests/contracts/test_structure_owners.py
```

These tests exercise admission, budgets, workspace consumers and import ownership.
Live provider calls require the configured credentials and runtime.

See [harness configuration](../../../docs/harnesses/README.md) and
[research workspace services](../../services/research/README.md).
