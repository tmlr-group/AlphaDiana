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
