# Test ownership

| Directory | Scope |
| --- | --- |
| `unit/` | Capability and workflow tests, grouped by their existing domain; some explicitly opt into external-runtime fixtures |
| `contracts/` | Public import/serialization/registry ownership and repository-layout contracts |
| `integration/` | Cross-capability, installed-provider, artifact and environment boundaries |
| `fixtures/` | Shared recorded fixtures; domain-specific fixtures remain next to their tests |

The structural move retains every pre-existing test function and parameterization.
Only module imports, repository-relative locations and owner assertions change.
External tests retain their prerequisite gates. Directory names do not authorize
GPU, containers, model downloads or external service execution.

Run `python -m pytest -q tests` in the qualified development environment. For
release acceptance, use the selected freshly installed artifact environment and
record exact node IDs, passes, skips and reasons. See
[validation](../docs/development/validation.md) and the machine-readable
[migration manifest](../docs/migrations/issue-139-final-layout.json).
