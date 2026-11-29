# DeepResearch preparation tests

Constructed local exports exercise the builders in
[the DeepResearch package](../../../../alphadiana/data_preprocess/deepresearch/README.md).

| File | Coverage |
| --- | --- |
| [test_deep_research_bench.py](test_deep_research_bench.py) | Stable builder routing, question/reference joins, privacy, reuse and invalid-input rejection. |
| [test_deep_research_datasets.py](test_deep_research_datasets.py) | Dataset-specific layouts, source provenance and changed-reference handling. |
| [test_deep_search.py](test_deep_search.py) | Official export fields, encryption, private metadata and GAIA subset selection. |

Run `python -m pytest -q tests/unit/data_preprocess/deepresearch` from the
repository root. Fixtures do not establish official evaluator integration.
