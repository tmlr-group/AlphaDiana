# Historical Bio imports

The historical `alphadiana.bio` namespace resolves here. Its Python imports
and module commands forward to benchmark schemas, saved evidence readers,
the Pi tool server and the example workflow.

[Packaged schemas](json/README.md) use the existing resource path.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`json/`](json/README.md) | JSON Schemas describe evaluation manifests, public tasks, candidate scores and knowledge-graph snapshots, nodes and edges. |
| [`apollo_artifact.py`](apollo_artifact.py) | Historical import for the saved Bio run reader. |
| [`celloracle_artifact.py`](celloracle_artifact.py) | Historical import for alphadiana.harness.direct_bio.celloracle_artifact. |
| [`content.py`](content.py) | Historical import for alphadiana.benchmarks.bio.content. |
| [`example.py`](example.py) | Run the Bio example from its previous module path. |
| [`gears_artifact.py`](gears_artifact.py) | Historical import for alphadiana.harness.direct_bio.gears_artifact. |
| [`gwas_prior.py`](gwas_prior.py) | Historical import for alphadiana.harness.direct_bio.gwas_prior. |
| [`knowledge_graph.py`](knowledge_graph.py) | Keep the documented Bio knowledge graph import available. |
| [`manifest.py`](manifest.py) | Historical import for alphadiana.benchmarks.bio.manifest. |
| [`materialization.py`](materialization.py) | Historical import for alphadiana.results.bio.materialization. |
| [`observations.py`](observations.py) | Keep the documented Bio trace inspector import available. |
| [`saved_episode.py`](saved_episode.py) | Keep the documented Bio episode reader import available. |
| [`schema_export.py`](schema_export.py) | Check the packaged Bio schemas from the previous module path. |
| [`score_artifact.py`](score_artifact.py) | Keep the documented Bio file binding import available. |
| [`single_cell_mcp.py`](single_cell_mcp.py) | Accept existing tool grants that name the previous MCP server module. |

## Domain contract and usage

- This package retains historical imports and commands. Current owners live in benchmarks, harness, results, and workflows.
- Change behavior at the current owner and preserve supported compatibility imports.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
