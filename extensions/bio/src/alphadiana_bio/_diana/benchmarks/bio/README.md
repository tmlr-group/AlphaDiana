# Bio benchmark artifact contracts

The benchmark layer owns manifest validation, public task content, knowledge-
graph records and candidate score artifacts. The JSON directory holds their
exchange schemas.

- [Packaged JSON Schemas](../../bio/json/README.md)

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`content.py`](content.py) | Approved Bio input contents, compared without cryptographic fingerprints. |
| [`knowledge_graph.py`](knowledge_graph.py) | Content-bound public KG snapshots and bounded read-only neighborhood queries. |
| [`manifest.py`](manifest.py) | Content-bound Bio manifests with public task projection and opaque answer IDs. |
| [`schema_export.py`](schema_export.py) | Check or write the Bio evaluation contracts' packaged JSON Schemas. |
| [`score_artifact.py`](score_artifact.py) | Versioned, task-bound candidate scores shared by direct Bio methods. |

## Domain contract and usage

- `manifest.py` separates public tasks from protected evaluators; `score_artifact.py` binds candidate scores.
- `knowledge_graph.py` validates public snapshots; `schema_export.py` owns generated schema resources.

## Verification

Use [the affected capability tests](../../../../../../../tests/integration/test_perturbhd_runner.py).

Parent guide: [Bio benchmark providers](../README.md).
