# Data preparation tests

Check catalog and task construction from fixture inputs. Domain children cover
Bio, mathematics and robotics.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio/`](bio/README.md) | Check public evidence snapshots, knowledge-graph and task records, and the PerturbHD preparation contract. |
| [`math/`](math/README.md) | Check task catalogs and qualification against the small AlgoTune and Horizon Math inputs. |
| [`robotics/`](robotics/README.md) | Exercise task catalogs, normalized rows, snapshots and provenance for the supported robotics datasets. |
| [`test_command_catalog.py`](test_command_catalog.py) | Checks builder help uses canonical catalog and keeps exit status; catalog rejects unknown module instead of importing it. |
| [`test_csv_records.py`](test_csv_records.py) | Checks csv preserves bom quotes multiline values and empty cells; malformed csv is rejected without lossy rows. |
| [`test_deep_research_bench.py`](test_deep_research_bench.py) | Checks research builder keys resolve to their implementations; join privacy and reuse. |
| [`test_deep_research_datasets.py`](test_deep_research_datasets.py) | Checks prepare privacy and reuse; changed reference requires refresh. |
| [`test_deep_search.py`](test_deep_search.py) | Checks official layouts and private metadata; gaia attachment metadata and explicit subset. |
| [`test_prepared_datasets.py`](test_prepared_datasets.py) | Prepared-data identity, source provenance, public/private projection, formats, schemas, digest checks, reuse policies, and concurrent publication. |
| [`test_public_reader.py`](test_public_reader.py) | Checks public reader never needs private files; public sdk does not import evaluation or optional runtimes. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/data_preprocess` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
