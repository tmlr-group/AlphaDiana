# AlphaDiana Bio extension

This package owns the Bio task contracts, GEARS and PerturbHD adapters, scoring,
Pi's Bio tool, saved-evidence readers and Bio analysis. Build `alphadiana-bio`
with the matching Diana version. The existing `alphadiana[bio]` extra selects the
companion, and Bio recipes keep their original component keys.

- [Task and result contract](docs/architecture/bio.md)
- [Bio benchmarks](docs/benchmarks/README.md)
- [Saved-evidence analysis](docs/analysis/README.md)
- [Registration entry point](src/alphadiana_bio/registration.py)
- [Historical imports and packaged schema resource path](src/alphadiana_bio/_diana/bio/README.md)

## Packaged JSON resources

- [Bio exchange schemas](src/alphadiana_bio/_diana/bio/json/README.md) define
  manifests, public tasks, candidate scores and knowledge-graph records.
- [STATE readout precheck schemas](src/alphadiana_bio/_diana/data_preprocess/bio/json/README.md)
  define the precheck specification and decision.
- [PerturbHD release records](src/alphadiana_bio/_diana/data_preprocess/bio/perturbhd/json/README.md)
  record manifests, receipts, evaluator bindings, and conformance reports.

## BioLLM batch entry points

[Analysis](src/alphadiana_bio/_diana/analysis/biollm_batch.py) computes metrics and
plots for saved embeddings. The [workflow command](src/alphadiana_bio/_diana/workflows/biollm_batch.py)
calls that library to write reports. The [BioLLM batch guide](docs/analysis/biollm-batch.md)
shows how to run it.

## Distribution notices

The companion ships [LICENSE](LICENSE) and [NOTICE.txt](NOTICE.txt). Its Apache
license text is copied from the repository root for standalone distribution.
Preserve the component-specific third-party notices and provenance resources.
