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
