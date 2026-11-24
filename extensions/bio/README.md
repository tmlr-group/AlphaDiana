# AlphaDiana Bio extension

This package owns the Bio task contracts, GEARS and PerturbHD adapters, scoring,
Pi's Bio tool, saved-evidence readers and Bio analysis. Build `alphadiana-bio`
with the matching Diana version. The existing `alphadiana[bio]` extra selects the
companion, and Bio recipes keep their original component keys.

- [Task and result contract](docs/architecture/bio.md)
- [Bio benchmarks](docs/benchmarks/README.md)
- [Saved-evidence analysis](docs/analysis/README.md)
- [Registration entry point](src/alphadiana_bio/registration.py)
- [Legacy imports and module commands](src/alphadiana_bio/_diana/bio/README.md)
