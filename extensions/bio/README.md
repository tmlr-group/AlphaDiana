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

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`docs/`](docs/README.md) | Start at Bio benchmark guides to configure a run. |
| [`src/`](src/README.md) | Use the package source for the files installed in Diana's namespace. |
| [`LICENSE`](LICENSE) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`NOTICE.txt`](NOTICE.txt) | Component licensing, attribution, or source provenance; retain with redistributed resources. |
| [`pyproject.toml`](pyproject.toml) | Runtime or build resource for pyproject; consumed by the adjacent implementation. |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](README.md) and the [installation availability guide](../../docs/getting-started/installation.md) before selecting a live profile.
- Preserve LICENSE/NOTICE files, generated schemas/catalogs, and source provenance when changing packaging or resources.

## Verification

Start with [Bio preparation and scoring tests](../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana extensions](../README.md).
