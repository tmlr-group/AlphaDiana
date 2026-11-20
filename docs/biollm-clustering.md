# BioLLM clustering report

Install AlphaDiana with the `bio-clustering` extra. Provide a local H5AD with
the saved cell embedding at `obsm["X_emb"]` and complete reference labels in
an `obs` column. The observation identifiers must be unique.

```sh
python -m alphadiana.workflows.biollm_clustering run embedding.h5ad report --label-key celltype
python -m alphadiana.workflows.biollm_clustering render report/clustering.json reopened.pdf
```

The workflow passes the embedding through Scanpy neighbors, default Leiden,
the six BioLLM scores, and UMAP with `min_dist=0.3`, in the order used by
the pinned [BioLLM task](https://github.com/BGIResearch/BioLLM/blob/23b5f46080c3c76c27f809ca07b3b51cd49efea6/biollm/tasks/cell_embedding.py).
Scanpy, UMAP and pandas use the versions specified by
[BioLLM requirements](https://github.com/BGIResearch/BioLLM/blob/23b5f46080c3c76c27f809ca07b3b51cd49efea6/requirements.txt).

`cells.h5ad` retains the ordered cell identifiers, labels, original
embedding, neighbor graph, Leiden assignments, and UMAP coordinates.
`clustering.json` records the scores, package versions, and hashes of the
input and saved cells.
Keep both files so the UMAP can be reopened without the original input.
The original two-panel plot is saved as `cluster_umap.pdf`.

In Python, call `cluster_embedding` from
`alphadiana.workflows.biollm_clustering` to get the annotated cells and
scores from an existing AnnData. Call `run_clustering_report` to write the
same bundle as the CLI. The output folder must be new.

Starting from a saved embedding places the workflow after model inference.
The original hPancreas scGPT asset and model run are tracked in
[#261](https://github.com/tmlr-group/AlphaDiana/issues/261).
For batch effects and historical ASW on a saved representation, see
[BioLLM saved-embedding evaluation](biollm-batch.md).
