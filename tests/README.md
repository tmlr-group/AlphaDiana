# Test ownership

| Directory | Scope |
| --- | --- |
| [Unit](unit/) | Capability and workflow tests grouped by owner |
| [Contracts](contracts/) | Public imports, serialization, migration checks and repository layout |
| [Integration](integration/) | Cross-capability, installed-provider, artifact and environment boundaries |
| [Fixtures](fixtures/) | Shared recorded inputs. Domain-specific fixtures live next to their tests. |
| [Models](models/) | TLA+ models and TLC drivers for job lifecycle invariants |
| [Proofs](proofs/) | Lean reference implementations, proofs and Python comparison drivers |
| [UI](ui/) | Browser exploration of the installed dashboard on local fixtures |

External tests declare their prerequisites. Check the fixture and environment
requirements before running GPU, container or service integration cases.

Run `python -m pytest -q tests` in the qualified development environment. For
release acceptance, use the selected freshly installed artifact environment and
record exact node IDs, passes, skips and reasons. See
[validation](../docs/development/validation.md) and the machine-readable
[migration manifest](../docs/migrations/issue-139-final-layout.json).
