# Explicit evaluation component composition

[`components.py`](components.py) loads built-in benchmarks, agents, sandboxes,
scorers, and metrics when requested. Importing this package does not start
services or import optional native runtimes.

| Registry | Canonical owner |
| --- | --- |
| Benchmarks | [`benchmarks/registry.py`](../../benchmarks/registry.py) |
| Agents | [`harness/registry.py`](../../harness/registry.py) |
| Sandboxes | [`harness/environments/registry.py`](../../harness/environments/registry.py) |
| Scorers | [`scorer/registry.py`](../../scorer/registry.py) |
| Metrics and observations | [`measurement/`](../../measurement/README.md) |

Capabilities register with their own registries; they do not import workflow
composition to register themselves. Add a built-in to its capability, then wire
its deferred loader into `components.py`.

Use `alphadiana.workflows.setup.components` and `alphadiana.measurement.observations`.
The removed `alphadiana.engine`, `alphadiana.workflows.components`, and
`alphadiana.workflows.observations` namespaces are not compatibility aliases.

The [ownership contracts](../../../tests/contracts/test_structure_owners.py)
check canonical registry identities, lazy imports, and removed namespaces.

Parent guide: [Evaluation workflows](../README.md).
