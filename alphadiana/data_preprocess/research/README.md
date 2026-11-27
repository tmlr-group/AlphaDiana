# Research dataset preparation

| Module | Input datasets |
| --- | --- |
| [DeepResearch Bench](deep_research_bench.py) | Local DeepResearch Bench questions and references |
| [Deep Research datasets](deep_research_datasets.py) | DeepResearch Bench, DeepResearchGym, and DeepConsult |
| [Deep Search](deep_search.py) | BrowseComp, BrowseComp-ZH, GAIA, and xbench-ds |

Each builder writes public and private records through the shared prepared
dataset SDK. The three Deep Research datasets carry
`grader_not_integrated` until an official evaluator is connected.

Import the builders from this package. The AlphaCore preparation commands
continue to resolve these modules through their existing builder keys.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`deep_research_bench.py`](deep_research_bench.py) | Prepare local DeepResearch Bench data. |
| [`deep_research_datasets.py`](deep_research_datasets.py) | Prepare local DeepResearch Bench, DeepResearchGym, and DeepConsult data. |
| [`deep_search.py`](deep_search.py) | Prepare local official Deep Search benchmarks. |

## Preparation contract

- Dataset preparation is usable independently of evaluation registries and native agent runtimes.
- The owning preparer binds declared sources, row identities, splits, and public/private projections before evaluation.
- Keep source provenance and prepared schema identities stable; change them through the existing preparation entry point.
- See [the prepared dataset SDK](../README.md) for executable usage and data contracts.

## Verification

Use [tests for this capability](../../../tests/unit/data_preprocess/README.md) to select affected tests.
Check the documented public entry point as well as local helpers when changing a contract.

Parent guide: [Prepared dataset SDK](../README.md).
