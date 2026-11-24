# Diana extensions

Diana implements harness, benchmark, scoring and saved-result interfaces.
The [Bio extension](bio/README.md) and [robotics extension](robotics/README.md)
build separate wheels and register their existing component keys when installed.
Each wheel owns a disjoint set of Python files and resources. Existing import
names continue to resolve when the matching extension is present.

Use the [installation guide](../docs/getting-started/installation.md) to build or
install the matching wheel set. Use the [benchmark catalog](../docs/benchmarks/README.md)
to find supported suites, runtime instructions and extension requirements.
