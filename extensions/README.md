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
