# BioLLM saved-embedding evaluation

These commands reproduce BioLLM's batch-effect, scIB and zero-shot ASW
evaluations on embeddings you have already saved. They implement evaluation
from BioLLM revision
[`23b5f46`](https://github.com/BGIResearch/BioLLM/tree/23b5f46080c3c76c27f809ca07b3b51cd49efea6).

## Input

- Install AlphaDiana with the `bio-biollm-batch` extra.
- Provide one H5AD that holds the original expression matrix and an embedding
  on the same ordered observation axis.
- Use the *input* to the clustering workflow. Its output `cells.h5ad` contains
  the graph and embedding but omits the original expression matrix.

## Commands

All commands are subcommands of `python -m alphadiana.workflows.biollm_batch`:

| Subcommand | Recipe | Main outputs |
| --- | --- | --- |
| `batch` | Current BioLLM batch effects (`scib-metrics` `Benchmarker`) | `batch_effect_bench.csv`, `batch_effect_raw.csv`, `scib_results.svg`, `report.json` |
| `legacy-scib` | Historical scIB integration (`scib_eval`) | `scib_raw.csv`, `scib_summary.json`, `report.json` |
| `legacy-asw` | Historical zero-shot ASW for one dataset | Score CSV |
| `plot-asw` | Polar chart of one or more ASW score CSVs | SVG |
| `compare-asw` | Cell-type vs batch ASW table | CSV, optional `--plot` chart |

`report.json` records the recipe, column keys, embedding key, cell count and
dependency versions.

### Current batch effects

```sh
python -m alphadiana.workflows.biollm_batch batch embedding.h5ad batch-report \
  --batch-key batch --label-key celltype
```

- Uses the original `Benchmarker` defaults, `obsm["X_emb"]`, and six neighbor
  workers.
- `batch_effect_bench.csv` is min–max scaled; `batch_effect_raw.csv` keeps the
  raw scores. With a single embedding, scaling sets each defined metric to zero.
- `scib_results.svg` plots the raw scores, as in BioLLM's plot call.
- BioLLM's requirements omit `scib-metrics`; Diana pins 0.5.6, which was
  released before the BioLLM source revision.

### Historical scIB integration

```sh
python -m alphadiana.workflows.biollm_batch legacy-scib embedding.h5ad scib-report \
  --batch-key batch --label-key celltype
```

- `--embedding-key` selects the `obsm` embedding (default `X_emb`).
- The source `scib_eval` passes the same AnnData as both inputs, with NMI, ARI,
  label and batch silhouettes, graph connectivity and PCR enabled.
- Clustering inside scIB may update the in-memory AnnData; the H5AD file is
  read-only in the CLI workflow.
- `scib_raw.csv` keeps undefined entries.
- `scib_summary.json` follows BioLLM's aggregation order: `avg_bio` averages
  NMI, ARI and label ASW; `avg_batch` averages connectivity and batch ASW. NaNs
  are dropped after the averages are computed.

### Historical zero-shot ASW

```sh
python -m alphadiana.workflows.biollm_batch legacy-asw embedding.h5ad cell-type.csv \
  --dataset liver --model scGPT X_scgpt --model scBERT X_scbert
python -m alphadiana.workflows.biollm_batch legacy-asw embedding.h5ad batch.csv \
  --dataset liver --label-key batch --model scGPT X_scgpt --model scBERT X_scbert
python -m alphadiana.workflows.biollm_batch plot-asw cell-type.csv asw.svg
python -m alphadiana.workflows.biollm_batch compare-asw cell-type.csv batch.csv comparison.csv \
  --plot comparison.pdf
```

- `--model NAME OBSM_KEY` is repeatable.
- Without `--label-key`, the recipe uses `celltype` when present and `CellType`
  otherwise, as in the
  [tutorial](https://github.com/BGIResearch/BioLLM/blob/23b5f46080c3c76c27f809ca07b3b51cd49efea6/docs/Cell_embedding.md).
  Pass a categorical batch column to run the same silhouette recipe on batches.
- Embedding NaNs are replaced with zero. The CSV holds both the silhouette and
  `(silhouette + 1) / 2`.
- With only one observed group, the scikit-learn error is raised.
- `plot-asw` accepts several score CSVs.
- For `compare-asw`, first combine the cell-type and batch files across
  datasets. Each file must have unique (`data`, `model`) pairs. The comparison
  uses the pairs present in both files and rejects an empty intersection.
- The chart and table use the scoring CSV's `data` and `aws` column names.

## Verify against BioLLM

The differential check runs the original BioLLM batch and integration functions
from a trusted copy of the fixed source on a complete saved input. It compares
raw and scaled scores, the scaled CSV, SVG labels and ASW.

```sh
python scripts/verify_biollm_batch.py /path/to/BioLLM embedding.h5ad comparison \
  --batch-key batch --label-key celltype
```

Both fixtures below matched in the same CPU environment and exercise the
evaluation stages on saved representations:

- a 216-cell synthetic matrix;
- a 427-cell public DIALOGUE subset (samples N9 and N23, with `CD8+ LP`,
  `Macrophages` and `TA2`), using 12-component PCA.

## Model execution evidence

These commands evaluate saved embeddings only. Reproducing BioLLM's model runs
and published values is not done here; the facts below record what the pinned
BioLLM repository provides.

**Configurations.** The pinned repository has 24 cell-embedding TOMLs under
`biollm/config/embeddings/cell_emb`.

- The four `gene_exp_emb` TOMLs select gene expression for Geneformer and scGPT,
  and cell embeddings for scBERT and scFoundation.
- The documentation also gives separate `gene`, `cell` and `gene-expression`
  examples. A `gene` loader call requires explicit gene IDs and does not produce
  a cell embedding.

| Model | Cell configurations in pinned BioLLM | Actual loader path | Public asset evidence |
| --- | --- | --- | --- |
| scGPT | blood, hPancreas, hPBMC, kidney, liver | `get_cell_embedding`, CLS | Zenodo contains `best_model.pt`, `args.json` and `vocab.json`. |
| Geneformer | blood, hPancreas, hPBMC, kidney, liver, Zheng68K | transcriptome tokenization and `get_embs`, mean non-padding pooling | Zenodo contains both weight formats, vocabulary, mapping and gene medians. |
| scBERT | blood, hPancreas, hPBMC, kidney, liver, Zheng68K | `get_cell_embedding`, CLS for blood, mean for the other five | Zenodo contains `panglao_pretrain.pth`, gene2vec and vocabulary. |
| scFoundation | blood, hPancreas, hPBMC, kidney, liver, Zheng68K | `get_cell_embedding`, max pooling | Zenodo contains `models.ckpt` and the vocabulary. |
| CellPLM | GSE155468 | ordered cell batches, then the loader restores cell order | The config names `20230926_85M.best.ckpt`; the BioLLM Zenodo ZIP has no CellPLM entries. |
| scMamba | Documentation-only cell recipe | `get_cell_embedding`, sequential sampler when `distributed=false` | The recipe points to a local `gst_ori_initemb` checkpoint and vocab; the BioLLM Zenodo ZIP has no scMamba entries. |

**Weights.** The [official Zenodo archive](https://zenodo.org/records/14189969)
lists the four weight families in its ZIP directory. File names establish asset
availability only; the original dataset, effective configuration and matching
loader outputs still need verification.

**Known config gap.** All packaged Geneformer and scFoundation `cell_emb` TOMLs,
and the packaged scBERT cell profiles other than blood, omit `var_key` and
`obs_key`, but the stock `CellEmbedding` task dereferences both. Resolve the
original column metadata before claiming that a repaired config reproduces the
task.

**Datasets.** The paper's
[Table S2](https://ars.els-cdn.com/content/image/1-s2.0-S2666389925001746-mmc3.xlsx)
identifies the source collections. Matching a source collection still requires
expression and axis checks against the authors' processed files; the original
merge is unresolved.

| Dataset | Current candidate |
| --- | --- |
| blood | CELLxGENE `10X_5-rep1` export, 7,750 cells |
| kidney | 6,044 cells |
| pancreas | Published Figshare file, 16,382 cells, with `tech` instead of the `batch` column named in BioLLM's recipe |
