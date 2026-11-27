# Diana extensions

Diana implements harness, benchmark, scoring and saved-result interfaces.
The [Bio extension](bio/README.md) and [robotics extension](robotics/README.md)
build separate wheels and register their existing component keys when installed.
Each companion installs in its own distribution directory. Diana discovers
its payload under the existing Python import names. This lets pip remove
files from a prior monolithic Diana wheel without deleting the companions.

Use the [installation guide](../docs/getting-started/installation.md) to build or
install the matching wheel set. Use the [benchmark catalog](../docs/benchmarks/README.md)
to find supported suites, runtime instructions and extension requirements.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | This package owns the Bio task contracts, GEARS and PerturbHD adapters, scoring, Pi's Bio tool, saved-evidence readers and Bio analysis. |
| [`robotics/`](robotics/README.md) | This package owns native robotics benchmarks, dataset preparation, episode execution and scoring. |

## Selecting a companion

- Bio and robotics install as separate distributions. Core Diana remains usable without their heavy runtime dependencies.
- Each companion registration loads only its requested capability families. Selecting a domain still requires its documented data, model, and runtime inputs.
- Build and inspect each companion independently; installing the core wheel alone does not install their resources.

Parent guide: [AlphaDiana repository](../README.md).
