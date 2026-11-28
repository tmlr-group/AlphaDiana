# DeepResearch dataset preparation

Prepare authorized local exports for research and search benchmarks. This package
owns source normalization, public/private projections and content provenance.
The interactive research workspace remains in
[services/research](../../services/research/README.md).

| Module | Inputs and output contract |
| --- | --- |
| [deep_research_bench.py](deep_research_bench.py) | Join DeepResearch Bench questions and private reference reports by task identity. |
| [deep_research_datasets.py](deep_research_datasets.py) | Normalize DeepResearch Bench, DeepResearchGym and DeepConsult exports. |
| [deep_search.py](deep_search.py) | Prepare BrowseComp, BrowseComp-ZH, GAIA validation and xbench-ds exports. |

Each builder writes through the [prepared dataset SDK](../README.md).
Dataset names, builder versions, row identities, provenance and split rules
remain defined by the builders. Preparation does not integrate official grading;
the recorded evaluation status remains `grader_not_integrated`.

## Entry points

Use the stable command catalog to select a builder:

```python
from alphadiana.data_preprocess.command_api import get_builder

builder = get_builder("prepare_deep_research")
assert builder.__name__ == "alphadiana.data_preprocess.deepresearch.deep_research_bench"
```

The other keys are `prepare_deep_research_datasets` and `prepare_deep_search`.
Existing AlphaCore CLI commands resolve the same keys. Python callers should
import the modules under `alphadiana.data_preprocess.deepresearch`.

## Verification

From the repository root, run:

```bash
python -m pytest -q tests/unit/data_preprocess/deepresearch
```

Tests cover joins, private-field exclusion, reuse, source drift, malformed rows
and GAIA subset handling with constructed inputs. They do not qualify upstream
datasets or execute official evaluators.
