# Curated Bio knowledge graphs

`alphadiana.data_preprocess.bio.prepare_knowledge_graph` imports local
publisher files into a content-bound SQLite snapshot. Apollo exposes the
snapshot through the optional `bio_kg_query` tool; Pi reaches it through the
existing Apollo MCP server. Preparation and querying need CPU only, with no
STATE checkpoint or model API.

## Source formats

| Source | Format | Input roles | Published data |
| --- | --- | --- | --- |
| VCWorld KG | `vcworld_json` | `nodes`, `edges` | `KG/nodes.json` and `KG/edges.json` in [Zenodo 18513982](https://doi.org/10.5281/zenodo.18513982) |
| PrimeKG | `primekg_csv` | `edges` | Original [PrimeKG CSV](https://doi.org/10.7910/DVN/IXA7BM), with relation and x/y ID/type/name/source columns |
| Hetionet | `hetionet_json` | `graph` | [Hetionet v1.0 JSON](https://github.com/hetio/hetionet/tree/main/hetnet/json), optionally `.bz2` |
| Hetionet | `hetionet_tsv` | `nodes`, `edges` | Official node TSV + edge SIF, optionally `.gz`; omits the JSON's individual attribution properties |
| PertKGE | `pertkge_tsv` | One or more of `process,cause,effect,test` | Headerless `head<TAB>relation<TAB>tail` from the [official demo data links](https://github.com/myzhengSIMM/PertKGE/tree/main/demo); Zenodo contains code, not the KG data |
| BioKG | `biokg_tsv` | `edges` | Headerless `biokg.links.tsv` or official ZIP from [v1.0.0](https://github.com/dsi-bdi/biokg/releases/tag/v1.0.0) |

Source rules:

- Download and extract files outside Git. The command never downloads data or
  unpickles objects.
- Record the exact revision, citation, applicable dataset and upstream terms,
  input roles and approved reference paths. Code licenses do not replace data
  terms: VCWorld's archive declares CC BY 4.0; BioKG v1 declares CC BY-NC 4.0
  with additional upstream restrictions.
- Each source declares `coverage` (`complete` or `subset`) and `selection`; a
  sampled file must be declared a subset.
- Every input needs an independent `reference_path` captured from the approved
  publisher material before preparation. Input bytes are compared directly with
  that reference. Identifiers are provenance metadata, not evidence that the
  graph is scientifically valid.

## Prepare and inspect

Install the matching Bio companion through `alphadiana[bio]`; the `data` extra
alone does not provide Bio modules. See the
[installation guide](../../../../docs/getting-started/installation.md#install-the-package)
for available candidate artifacts.

**1. Write `spec.json`** beside the input files:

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

**2. Prepare** into a new output directory:

```bash
python -m alphadiana.data_preprocess.bio.prepare_knowledge_graph \
  --spec /data/kg/spec.json --out /data/kg/snapshot
```

It prints a `KGFileReference` with the manifest path and the approved
manifest reference. The manifest records source provenance and counts and an
approved database reference.

**3. Query** the snapshot:

```python
from pathlib import Path
from alphadiana.benchmarks.bio.knowledge_graph import KGFileReference, KnowledgeGraphSnapshot

ref = KGFileReference(path="/data/kg/snapshot/manifest.json",
                reference_path="/data/kg/snapshot/manifest.reference.json")
with KnowledgeGraphSnapshot(ref, base=Path.cwd()) as kg:
    print(kg.lookup("PHYHIP"))  # exact matches; inspect ambiguity
    # Select explicit node_id values, then kg.query([node_id], max_hops=2).
```

Failure behaviour:

- A failed preparation publishes no manifest. Inspect or remove its incomplete
  directory before retrying.
- Exceeding a budget fails instead of silently sampling. The Python function
  also accepts `max_input_bytes`, `max_nodes` and `max_edges` budgets.

## Query limits

| Parameter | Limit |
| --- | --- |
| `lookup` result `limit` | 1–50 |
| Starting nodes per query | at most 50 unique IDs |
| `max_hops` | 1–2 (default 1) |
| `max_edges` returned | 1–100 (default 20) |
| Relation filters | at most 50 unique names |

Traversal explores both endpoints of each edge. Empty starting nodes return
empty evidence with provenance.

## Evidence semantics

**Nodes and names**

- Nodes keep source IDs, namespaces, types and attributes. Similar names never
  merge across sources.
- BioKG and PertKGE triplet IDs remain source-local entities; protein/gene
  aliases are not guessed.
- When a publisher uses several names for the same stable namespace/type/ID,
  curation keeps the first as the primary name and records
  `source_name_variants` in node attributes; original row names stay on their
  edges. Lookup matches IDs and the primary name. No equivalence is guessed
  between different IDs.
- VCWorld optional `NaN` annotations become JSON `null`; required identities
  reject missing or nonfinite values.

**Edges and direction**

- Hetionet backward endpoints are normalized, with `source_direction` kept.
- Unknown direction or sign stays unknown; PPI is not converted into signed
  causal evidence.
- Edge IDs encode the source ID, revision and row locator as URL-escaped
  components separated by slashes. Older snapshots with independent references
  stay readable and keep their stored edge IDs.

**Results**

- Query results (version 2) expose source IDs, revisions, input roles, row
  locators, citations, subset warnings and truncation. Read source provenance
  and the returned candidate mappings in place of the former digest fields.
- Missing evidence describes coverage, not a measured zero perturbation effect.
  Neighborhoods are not causal paths.
- KG evidence is not a score.

**Background vs experimental evidence**

- `effect` and `test` roles require explicit non-background source admission.
- Queries return `background` edges only by default. Direct operator queries can
  explicitly include other evidence; Apollo's model tool always excludes it.
- Never import private benchmark outcomes as public background.

## Storage

- Preparation keeps `graph.reference.sqlite3` beside the generated database,
  adding one database-sized approval copy.
- At runtime, bytes are compared and copied in bounded chunks, and the copy is
  checked before SQLite integrity/count checks and read-only queries. Provision
  space for both published copies plus each active reader's private copy.
- The context manager or `close()` releases the private copy.
- Never overwrite approved references in place; issue a new revision instead.
