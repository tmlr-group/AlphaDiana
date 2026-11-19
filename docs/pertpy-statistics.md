# Pertpy statistical tests

Install AlphaDiana with the `bio-statistics` extra to use these Python APIs.

## Energy-distance permutation test

Use an AnnData object with cell coordinates in `obsm["X_pca"]` and labels in
`obs["perturbation"]`. Pass `obsm_key` and `groupby` to select other keys.

```python
from alphadiana.analysis.energy_distance_permutation import permutation_test_energy_distance

tests = permutation_test_energy_distance(cells, contrast="control", random_state=142)
```

Each observed group is tested against the contrast. The result keeps the first
occurrence order and categorical metadata of the observed groups. It reports
the distance, raw and adjusted p-values, and both significance flags. Defaults
are 1,000 shuffles and Holm–Šidák correction at 0.05. The contrast participates
in the correction family and is then reported with distance zero and p-values
of one, following pertpy.

The default `method="precomputed"` retains one pairwise distance matrix per
group tested. Choose `method="direct"` to recompute means from cell coordinates
for each draw. Each path is repeatable with a seed. The two paths visit groups
in different orders and can produce different draws with the same seed.
Keep the Numba version and thread count fixed when repeating a run that
includes tied distances. Both paths follow the
[pinned pertpy implementation](https://github.com/scverse/pertpy/blob/9829c1a284c7bd2e9e5706fd4a743f46f45fb875/src/pertpy/tools/_distances/_distance_tests.py).

## Fixed-effect differential expression

Use an AnnData object with one observation per sample. Choose the expression
scale before fitting. Set `layer` to select a dense or sparse expression layer
and `mask` to select a Boolean column in `var`.

```python
from alphadiana.analysis.expression_ols import fit_ols_expression

fit = fit_ols_expression(samples, design="~ condition + batch", layer="log_expression")
case = fit.contrast(column="condition", baseline="control", group_to_compare="case")
genes = fit.test_contrasts({"case vs control": case})
```

`fit.design` exposes the fitted design. You can also pass a numeric design
with samples in AnnData order and supply a positional contrast vector. A
labeled design or contrast must have axes in the fitted order. Results contain
the coefficient contrast (`log_fc`), standard error (`sd`), t statistic,
raw p-value, and Benjamini–Hochberg adjusted p-value per gene. The adjustment
and p-value sort are applied within each contrast. Because OLS uses the
supplied expression scale, `log_fc` is in log units when the input is logged.

This API implements the fixed-effect OLS path of
[pertpy Statsmodels](https://github.com/scverse/pertpy/blob/9829c1a284c7bd2e9e5706fd4a743f46f45fb875/src/pertpy/tools/_differential_gene_expression/_statsmodels.py).
Other distance metrics, pseudobulk aggregation, and additional DE backends
are tracked in [#262](https://github.com/tmlr-group/AlphaDiana/issues/262).
