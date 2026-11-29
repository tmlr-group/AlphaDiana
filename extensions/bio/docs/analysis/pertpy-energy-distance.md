# Pertpy energy distance

Computes pertpy's pairwise energy distance between perturbation groups on a
precomputed representation and renders the tutorial heatmap.

## Run

Install AlphaDiana with the `bio-distance` extra. The input is a local H5AD
with a precomputed representation. The defaults (`obsm["X_pca"]`,
`obs["perturbation"]`) match the published
[distance example](https://exampledata.scverse.org/pertpy/distances_example_data.h5ad).

```sh
python -m alphadiana.workflows.pertpy_distance run distances_example_data.h5ad energy-distance
python -m alphadiana.workflows.pertpy_distance render energy-distance/distance.json reopened.svg
```

| Option (`run`) | Default | Meaning |
| --- | --- | --- |
| `--groupby` | `perturbation` | `obs` column with group labels |
| `--obsm-key` | `X_pca` | Representation to use |
| `--group` | all groups, in first-occurrence order | Repeat for an ordered subset of observed labels |

The output directory must be new. `render` redraws the heatmap from the JSON
alone.

In Python:

- `pairwise_energy_distance` (`alphadiana.analysis.energy_distance`) takes an
  existing AnnData and returns a DataFrame with both axes named after the
  grouping column.
- `run_energy_distance` (`alphadiana.workflows.pertpy_distance`) takes input
  and output paths and runs the same workflow as the CLI.

## Method

The method and workflow follow the
[pertpy 1.5.1 implementation](https://github.com/scverse/pertpy/blob/9829c1a284c7bd2e9e5706fd4a743f46f45fb875/src/pertpy/tools/_distances/_distances.py)
and the [pinned tutorial](https://github.com/scverse/pertpy-tutorials/blob/ea580ba10a982426be5c55bf114ad46a98f7d1d1/distances.ipynb).

- Euclidean distance between cells, averaged over all ordered within-group
  pairs, including each self-pair. Bootstrapping is disabled.
- Dense and sparse real-valued representations are accepted; distance
  arithmetic uses float64.
- Duplicate, missing and unknown group labels and non-finite selected values
  are rejected.
- A single group produces a one-cell heatmap with clustering disabled.

## Outputs

- `distance.json`: source H5AD path and hash, method settings, both axes via the
  shared ordered group list, categorical axis metadata, and the full matrix.
- SVG heatmap: seaborn's default clustering with the tutorial's `robust=True`
  and `figsize=(10, 10)`.

## Reference comparison

Compared against the original distance module from the pinned pertpy checkout.

- Environment: macOS arm64, Python 3.13.2, AnnData 0.12.3, NumPy 2.3.5,
  pandas 3.1.1, SciPy 1.18.1, Numba 0.63.1, seaborn 0.13.2, Matplotlib 3.10.7.
- Input: the released 3,200-cell example with the 50-column float32 PCA
  representation (SHA-256
  `9eeec73fc7f8920bc261417f5e6ec452f1dd1ea5dcf9dac87cc5c2fb5c2f576c`).

Results:

- All 1,024 entries agreed within `rtol=1e-6, atol=1e-7` (maximum absolute
  difference `9.87e-9`).
- Both axes kept their order, name and categorical metadata. An explicitly
  ordered subset also matched.
- The offline heatmap kept the reference row and column clustering order and
  matched the color limits within the same tolerance.
- The pinned upstream path raises `TypeError` on sparse PCA; Diana accepts it
  and returns the same result as on the dense equivalent.
