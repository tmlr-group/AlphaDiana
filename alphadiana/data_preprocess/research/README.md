# Research dataset preparation

| Module | Input datasets |
| --- | --- |
| [DeepResearch Bench](deep_research_bench.py) | Local DeepResearch Bench questions and references |
| [Deep Research datasets](deep_research_datasets.py) | DeepResearch Bench, DeepResearchGym, and DeepConsult |
| [Deep Search](deep_search.py) | BrowseComp, BrowseComp-ZH, GAIA, and xbench-ds |

Each builder writes public and private records through the shared prepared
dataset SDK. The three Deep Research datasets carry
`grader_not_integrated` until an official evaluator is connected.

Use these modules for new imports. The existing builder keys and AlphaCore
preparation commands continue to use the same implementations. The
[legacy import modules](_legacy/README.md) preserve existing Python imports.
