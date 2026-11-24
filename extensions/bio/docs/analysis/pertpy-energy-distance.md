# Pertpy energy distance

Install AlphaDiana with the `bio-distance` extra. This workflow requires a local
H5AD with a precomputed representation. The defaults use `obsm["X_pca"]`
and `obs["perturbation"]` from the published
[distance example](https://exampledata.scverse.org/pertpy/distances_example_data.h5ad).

```sh
python -m alphadiana.workflows.pertpy_distance run distances_example_data.h5ad energy-distance
python -m alphadiana.workflows.pertpy_distance render energy-distance/distance.json reopened.svg
```

Use `--groupby` and `--obsm-key` to select different keys. Repeat `--group`
for an ordered subset of observed labels. With no subset, the order is the
first occurrence of each label. The output directory must be new.

In Python, call `pairwise_energy_distance` from
`alphadiana.analysis.energy_distance` with an existing AnnData object.
It returns a DataFrame with both axes named after the grouping column.
Call `run_energy_distance` from `alphadiana.workflows.pertpy_distance`
with input and output paths to run the same workflow as the CLI.

The method uses Euclidean distance between cells and averages over all ordered
within-group pairs, including each self-pair. Bootstrapping is disabled. Diana
accepts dense and sparse real-valued representations and uses float64 for
distance arithmetic. The workflow rejects duplicate, missing, and unknown
group labels and non-finite selected values. A single group produces a
one-cell heatmap with clustering disabled.

`distance.json` stores the source H5AD path and hash, method settings, both
axes through the shared ordered group list, categorical axis metadata, and the
full matrix. The SVG
uses seaborn's default clustering and the tutorial's `robust=True` and
`figsize=(10, 10)` settings. The `render` command uses the JSON alone.

The method and workflow follow the
[pertpy 1.5.1 implementation](https://github.com/scverse/pertpy/blob/9829c1a284c7bd2e9e5706fd4a743f46f45fb875/src/pertpy/tools/_distances/_distances.py)
and the [pinned tutorial](https://github.com/scverse/pertpy-tutorials/blob/ea580ba10a982426be5c55bf114ad46a98f7d1d1/distances.ipynb).

## Reference comparison

The comparison used the original distance module from the pinned pertpy
checkout on macOS arm64 with Python 3.13.2, AnnData 0.12.3, NumPy 2.3.5,
pandas 3.1.1, SciPy 1.18.1, Numba 0.63.1, seaborn 0.13.2, and Matplotlib 3.10.7.
It used the released 3,200-cell example with the 50-column float32 PCA
representation. Its SHA-256 is
`9eeec73fc7f8920bc261417f5e6ec452f1dd1ea5dcf9dac87cc5c2fb5c2f576c`.

All 1,024 entries agreed within `rtol=1e-6, atol=1e-7` with a maximum absolute
difference of `9.87e-9`. Both axes retained their order, name, and categorical
metadata. An explicitly ordered subset also matched. The offline heatmap
retained the reference row and column clustering order and matched the color
limits within the same tolerance. The pinned upstream path raises `TypeError`
on sparse PCA. Diana accepts it and returns the same result as on its dense
equivalent.
