# Curated Bio knowledge graphs

`alphadiana.data_preprocess.bio.prepare_knowledge_graph` imports local publisher
files into a content-bound SQLite snapshot. Apollo exposes it through optional
`bio_kg_query`; Pi uses the existing Apollo MCP server. Preparation/querying
needs CPU only, without a STATE checkpoint or model API.

## Source formats

| Source | Format | Input roles | Published data |
| --- | --- | --- | --- |
| VCWorld KG | `vcworld_json` | `nodes`, `edges` | `KG/nodes.json` and `KG/edges.json` in [Zenodo 18513982](https://doi.org/10.5281/zenodo.18513982) |
| PrimeKG | `primekg_csv` | `edges` | Original [PrimeKG CSV](https://doi.org/10.7910/DVN/IXA7BM), with relation and x/y ID/type/name/source columns |
| Hetionet | `hetionet_json` | `graph` | [Hetionet v1.0 JSON](https://github.com/hetio/hetionet/tree/main/hetnet/json), optionally `.bz2` |
| Hetionet | `hetionet_tsv` | `nodes`, `edges` | Official node TSV + edge SIF, optionally `.gz`; omits the JSON's individual attribution properties |
| PertKGE | `pertkge_tsv` | One or more of `process,cause,effect,test` | Headerless `head<TAB>relation<TAB>tail` from the [official demo data links](https://github.com/myzhengSIMM/PertKGE/tree/main/demo); Zenodo contains code, not the KG data |
| BioKG | `biokg_tsv` | `edges` | Headerless `biokg.links.tsv` or official ZIP from [v1.0.0](https://github.com/dsi-bdi/biokg/releases/tag/v1.0.0) |

Download/extract files outside Git. Record exact revision, citation, applicable
dataset/upstream terms, input roles and approved reference paths. Code licenses do not replace data
terms. VCWorld's archive declares CC BY 4.0; BioKG v1 declares CC BY-NC 4.0 with
additional upstream restrictions. The command never downloads data or unpickles
objects. Each source declares `coverage` (`complete`/`subset`) and `selection`;
a sampled file must be a subset. Every input also needs an independent
`reference_path` captured from the approved publisher material before preparation.
Input bytes are compared directly with that reference; identifiers remain
provenance metadata, not evidence that the graph is scientifically valid.

## Prepare and inspect

Install the matching Bio companion through `alphadiana[bio]`; the `data` extra
alone does not provide Bio modules. Follow the
[installation guide](../../../../docs/getting-started/installation.md#install-the-package)
for available candidate artifacts. Write `spec.json` beside the input files:

```json
{"sources": [{
  "source_id": "primekg",
  "revision": "dataverse-file-6180620",
  "citation_url": "https://doi.org/10.7910/DVN/IXA7BM",
  "license": "record the applicable dataset and upstream terms here",
  "coverage": "subset",
  "selection": "first 20 edges; original header retained",
  "format": "primekg_csv",
  "inputs": {"edges": {
    "path": "primekg-excerpt.csv",
    "reference_path": "approved/primekg-excerpt.csv"
  }}
}]}
```

```bash
python -m alphadiana.data_preprocess.bio.prepare_knowledge_graph \
  --spec /data/kg/spec.json --out /data/kg/snapshot
```

The output directory must be new. Preparation prints a `KGFileReference` containing
the manifest path and approved manifest reference.
The manifest records source provenance/counts and an approved database reference. Failed preparation publishes no manifest; inspect/remove
its incomplete directory before retrying. Budget overflow fails instead of
silently sampling. The Python function also accepts `max_input_bytes`,
`max_nodes` and `max_edges` budgets.

```python
from pathlib import Path
from alphadiana.benchmarks.bio.knowledge_graph import KGFileReference, KnowledgeGraphSnapshot

ref = KGFileReference(path="/data/kg/snapshot/manifest.json",
                reference_path="/data/kg/snapshot/manifest.reference.json")
with KnowledgeGraphSnapshot(ref, base=Path.cwd()) as kg:
    print(kg.lookup("PHYHIP"))  # exact matches; inspect ambiguity
    # Select explicit node_id values, then kg.query([node_id], max_hops=2).
```

## Evidence semantics

Nodes retain source IDs, namespaces, types and attributes. Similar names never
merge across sources. BioKG/PertKGE triplet IDs remain source-local entities;
protein/gene aliases are not guessed. VCWorld optional `NaN` annotations become
JSON `null`; required identities reject missing/nonfinite values. Hetionet
backward endpoints are normalized with `source_direction` retained. Unknown
direction/sign stays unknown; PPI is not converted into signed causal evidence.

When a publisher uses multiple names for the same stable namespace/type/ID,
curation retains the first primary name and records `source_name_variants` in
node attributes; original row names remain on their edges. Lookup matches IDs
and the primary name. This records publisher naming variation without guessing
equivalence between different IDs.

Traversal explores both endpoints, bounded to two hops, 50 starting nodes,
50 relation filters and 100 returned edges. Empty starting nodes return empty
evidence with provenance. Version 2 results expose source IDs, revisions, input roles, row locators, citations,
subset warnings and truncation. Missing evidence describes coverage, not a
measured zero perturbation effect; neighborhoods are not causal paths.

`effect`/`test` roles require explicit non-background source admission. Queries
default to `background` edges only. Direct operator queries can explicitly
include other evidence; Apollo's model tool always excludes it. Never import
private benchmark outcomes as public background. KG evidence is not a score.

Preparation retains `graph.reference.sqlite3` alongside the generated database,
adding one database-sized approval copy. Runtime compares/copies bytes in bounded
chunks and checks the copied result before SQLite integrity/count checks and
read-only queries. Provision space for both published copies and each active
reader's private copy. Never overwrite approved references in place; issue a new
revision instead. The context manager or `close()` releases the private copy.


New edge IDs encode the source ID, revision and row locator as URL-escaped
components separated by slashes. Old snapshots with independent references
remain readable and keep their stored edge IDs. Consumers of the v2 query
result should read source provenance and the returned candidate mappings in
place of the former digest fields.
