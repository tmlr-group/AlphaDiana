# AlphaDiana robotics extension

This companion package owns Diana's native robotics benchmarks, dataset
preparation, episode execution and scoring.

- Install it through the `alphadiana[robotics]` extra, or build
  `alphadiana-robotics` separately; it requires the matching Diana version
  (0.2.4).
- With it installed, the registered benchmark, agent and scorer keys are
  available. Physical code stays in the companion namespace; registered
  payloads keep the established `alphadiana.*` import paths.
- Read the [installation availability guide](../../docs/getting-started/installation.md)
  before selecting a live profile.

Start here:

- [Robotics benchmarks and runtime requirements](docs/benchmarks/robotics.md)
- [General RoboDojo baselines](docs/benchmarks/robotics-general-baselines.md)
- [Prepared sources and catalogs](src/alphadiana_robotics/_diana/data_preprocess/robotics/README.md)
- [Catalog authority and provenance](src/alphadiana_robotics/_diana/benchmarks/robotics/README.md#sources-and-licensing)
- [Direct VLA harness](src/alphadiana_robotics/_diana/harness/direct_vla/README.md)
- [Registration entry point](src/alphadiana_robotics/registration.py)

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`docs/`](docs/README.md) | Benchmark guides: preparation, direct and served execution, and how to interpret episode evidence. |
| [`src/`](src/README.md) | Package source for the files installed in Diana's namespace. |
| [`LICENSE`](LICENSE), [`NOTICE.txt`](NOTICE.txt) | Component licensing and attribution; retain with redistributed resources. |
| [`pyproject.toml`](pyproject.toml) | Companion version, matching Diana/Core dependencies, build backend, package selection, bundled catalogs and runtime references. |

## Distribution notices

The companion ships [LICENSE](LICENSE) and [NOTICE.txt](NOTICE.txt); its Apache
license text is copied from the repository root for standalone distribution.
When changing packaging or resources, preserve the LICENSE/NOTICE files, the
component-specific third-party notices, generated schemas/catalogs and source
provenance resources.

## Verification

Use [the affected capability tests](../../tests/README.md).

Parent guide: [Diana extensions](../README.md).
