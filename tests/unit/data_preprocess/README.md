# Data preparation tests

Check catalog and task construction from fixture inputs. Domain children cover
Bio, mathematics and robotics.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Check public evidence snapshots, knowledge-graph and task records, and the PerturbHD preparation contract. |
| [`math/`](math/README.md) | Check task catalogs and qualification against the small AlgoTune and Horizon Math inputs. |
| [`robotics/`](robotics/README.md) | Exercise task catalogs, normalized rows, snapshots and provenance for the supported robotics datasets. |
| [`test_command_catalog.py`](test_command_catalog.py) | 3 test functions covering builder help uses canonical catalog and keeps exit status; catalog rejects unknown module instead of importing it. |
| [`test_csv_records.py`](test_csv_records.py) | 2 test functions covering csv preserves bom quotes multiline values and empty cells; malformed csv is rejected without lossy rows. |
| [`test_deep_research_bench.py`](test_deep_research_bench.py) | 3 test functions covering research builder keys resolve to their implementations; join privacy and reuse. |
| [`test_deep_research_datasets.py`](test_deep_research_datasets.py) | 11 test functions covering prepare privacy and reuse; changed reference requires refresh. |
| [`test_deep_search.py`](test_deep_search.py) | 5 test functions covering official layouts and private metadata; gaia attachment metadata and explicit subset. |
| [`test_prepared_datasets.py`](test_prepared_datasets.py) | 35 test functions covering commit directory treats backup cleanup as post commit; jsonl roundtrip preserves unicode separators. |
| [`test_public_reader.py`](test_public_reader.py) | 3 test functions covering public reader never needs private files; public sdk does not import evaluation or optional runtimes. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
