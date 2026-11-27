# AlphaDiana robotics extension

This package owns native robotics benchmarks, dataset preparation, episode
execution and scoring. Build `alphadiana-robotics` with the matching Diana
version. The existing `alphadiana[robotics]` extra selects the companion.
Registered benchmark, agent and scorer keys remain available with it installed.

- [Robotics benchmarks and runtime requirements](docs/benchmarks/robotics.md)
- [Prepared sources and catalogs](src/alphadiana_robotics/_diana/data_preprocess/robotics/README.md)
- [Catalog authority and compatibility views](src/alphadiana_robotics/_diana/benchmarks/robotics/README.md#sources-and-licensing)
- [Direct VLA harness](src/alphadiana_robotics/_diana/harness/direct_vla/README.md)
- [Registration entry point](src/alphadiana_robotics/registration.py)

## Distribution notices

The companion ships [LICENSE](LICENSE) and [NOTICE.txt](NOTICE.txt). Its Apache
license text is copied from the repository root for standalone distribution.
Preserve the component-specific third-party notices and provenance resources.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`docs/`](docs/README.md) | Robotics benchmarks links to preparation, direct and served executions, and the rules for interpreting episode evidence. |
| [`src/`](src/README.md) | Use the package source for the files installed in Diana's namespace. |
| [`LICENSE`](LICENSE) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`NOTICE.txt`](NOTICE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`pyproject.toml`](pyproject.toml) | Runtime or build resource for pyproject; consumed by the adjacent implementation. |

## Companion packaging and entry points

- The `alphadiana-robotics` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](README.md) and the [installation availability guide](../../docs/getting-started/installation.md) before selecting a live profile.
- Preserve LICENSE/NOTICE files, generated schemas/catalogs, and source provenance when changing packaging or resources.

## Verification

Start with [robotics preparation tests](../../tests/unit/data_preprocess/robotics/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana extensions](../README.md).
