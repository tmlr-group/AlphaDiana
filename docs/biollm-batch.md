# BioLLM saved-embedding evaluation

Install AlphaDiana with the `bio-biollm-batch` extra. Use the original
expression matrix and an embedding on the same ordered observation axis in
one H5AD. Use the input to the clustering workflow. Its output `cells.h5ad`
contains the graph and embedding but omits the original expression matrix.
These commands implement evaluation from BioLLM revision
[`23b5f46`](https://github.com/BGIResearch/BioLLM/tree/23b5f46080c3c76c27f809ca07b3b51cd49efea6).

## Current batch effects

```sh
python -m alphadiana.workflows.biollm_batch batch embedding.h5ad batch-report --batch-key batch --label-key celltype
```

This uses the original `Benchmarker` defaults, `obsm["X_emb"]`, and six
neighbor workers. `batch_effect_bench.csv` uses min–max scaling and
`batch_effect_raw.csv` retains the raw scores. With a single embedding,
scaling sets each defined metric to zero. `scib_results.svg` uses the raw
scores, as in BioLLM's plot call. `report.json` records the recipe, column keys and
dependency versions. The BioLLM requirements omit `scib-metrics`; Diana
pins 0.5.6, which was released before the BioLLM source revision.

## Historical scIB integration

```sh
python -m alphadiana.workflows.biollm_batch legacy-scib embedding.h5ad scib-report --batch-key batch --label-key celltype
```

The source `scib_eval` uses the same AnnData on both inputs, with NMI, ARI,
label and batch silhouettes, graph connectivity and PCR enabled. The
clustering inside scIB may update the input AnnData; the original H5AD is
read-only in the CLI workflow. `scib_raw.csv` retains undefined entries.
`scib_summary.json` follows BioLLM's aggregation order. `avg_bio` averages
NMI, ARI and label ASW. `avg_batch` averages connectivity and batch ASW.
The summary drops NaNs after computing the averages.

## Historical zero-shot ASW

```sh
python -m alphadiana.workflows.biollm_batch legacy-asw embedding.h5ad cell-type.csv --dataset liver --model scGPT X_scgpt --model scBERT X_scbert
python -m alphadiana.workflows.biollm_batch legacy-asw embedding.h5ad batch.csv --dataset liver --label-key batch --model scGPT X_scgpt --model scBERT X_scbert
python -m alphadiana.workflows.biollm_batch plot-asw cell-type.csv asw.svg
python -m alphadiana.workflows.biollm_batch compare-asw cell-type.csv batch.csv comparison.csv --plot comparison.pdf
```

The [tutorial](https://github.com/BGIResearch/BioLLM/blob/23b5f46080c3c76c27f809ca07b3b51cd49efea6/docs/Cell_embedding.md)
uses `celltype` when present and `CellType` otherwise. Pass a categorical
batch column explicitly to run the same silhouette recipe on batches.
The recipe replaces embedding NaNs with zero and writes both silhouette
and `(silhouette + 1) / 2`. It raises the scikit-learn error when there is
only one observed group. The polar chart accepts several score CSVs.
For a comparison table, combine the cell-type and batch files across datasets
before calling `compare-asw`. Each file must have unique `data` and `model`
pairs. The comparison uses the pairs present in both files and rejects an
empty intersection. The chart and table use the scoring CSV's `data` and `aws` names.

## Verify against BioLLM

Run the differential check with a trusted copy of the fixed BioLLM source and
a complete saved input. It executes the original batch and integration functions
and compares raw and scaled scores, the scaled CSV, SVG labels and ASW.

```sh
python scripts/verify_biollm_batch.py /path/to/BioLLM embedding.h5ad comparison --batch-key batch --label-key celltype
```

The same CPU environment matched on a 216-cell synthetic matrix and a
427-cell public DIALOGUE subset (samples N9 and N23, with `CD8+ LP`,
`Macrophages` and `TA2`). The latter uses 12-component PCA. Both fixtures
exercise the evaluation stages on saved representations.

## Model execution evidence

For [#265](https://github.com/tmlr-group/AlphaDiana/issues/265), the
repository provides 24 cell-embedding TOMLs under `biollm/config/embeddings/cell_emb`.
The four `gene_exp_emb` TOMLs currently select gene expression for Geneformer
and scGPT and cell embeddings for scBERT and scFoundation. The documentation
also provides separate `gene`, `cell` and `gene-expression` examples. A `gene`
loader call requires explicit gene IDs and does not produce a cell embedding.

| Model | Cell configurations in the package | Actual loader path | Public asset evidence |
| --- | --- | --- | --- |
| scGPT | blood, hPancreas, hPBMC, kidney, liver | `get_cell_embedding`, CLS | Zenodo contains `best_model.pt`, `args.json` and `vocab.json`. |
| Geneformer | blood, hPancreas, hPBMC, kidney, liver, Zheng68K | transcriptome tokenization and `get_embs`, mean non-padding pooling | Zenodo contains both weight formats, vocabulary, mapping and gene medians. |
| scBERT | blood, hPancreas, hPBMC, kidney, liver, Zheng68K | `get_cell_embedding`, CLS for blood, mean for the other five | Zenodo contains `panglao_pretrain.pth`, gene2vec and vocabulary. |
| scFoundation | blood, hPancreas, hPBMC, kidney, liver, Zheng68K | `get_cell_embedding`, max pooling | Zenodo contains `models.ckpt` and the vocabulary. |
| CellPLM | GSE155468 | ordered cell batches, then the loader restores cell order | The config names `20230926_85M.best.ckpt`; the BioLLM Zenodo ZIP has no CellPLM entries. |
| scMamba | Documentation-only cell recipe | `get_cell_embedding`, sequential sampler when `distributed=false` | The recipe points to a local `gst_ori_initemb` checkpoint and vocab; the BioLLM Zenodo ZIP has no scMamba entries. |

The [official Zenodo archive](https://zenodo.org/records/14189969) lists the four
weight families in its ZIP directory. File names establish asset availability;
the original dataset, effective configuration and matching loader outputs
still need verification. All packaged Geneformer and scFoundation `cell_emb` TOMLs,
and the packaged scBERT cell profiles other than blood, omit `var_key` and `obs_key`.
The stock `CellEmbedding` task dereferences both keys. Resolve the original
column metadata before claiming that a repaired config reproduces the task.
Those model runs and their historical published values remain tracked by #265.

The paper's [Table S2](https://ars.els-cdn.com/content/image/1-s2.0-S2666389925001746-mmc3.xlsx)
identifies the source collections. The CELLxGENE candidate for blood is the
`10X_5-rep1` export with 7,750 cells. The current kidney candidate has 6,044
cells. The source collection match still requires expression and axis checks
against the authors' processed files. The published Figshare pancreas file
has 16,382 cells and `tech` instead of the `batch` column named in BioLLM's
recipe. The original merge remains tracked by #261.
