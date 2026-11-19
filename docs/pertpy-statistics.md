# Pertpy statistical tests

Install AlphaDiana with the `bio-statistics` extra to use these Python APIs.

## Reference datasets

Install `alphadiana[bio-reference-data]` with Python 3.13 to load the
public tutorial data.
Use `available_pertpy_datasets()` to discover the supported names. The
registry records the original filenames and SHA-256 digests from the
published inputs used with pertpy 1.5.1.

```python
from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset

adata = load_pertpy_dataset("distance_example")
multimodal = load_pertpy_dataset("papalexi_2021", path="papalexi_2021.h5mu")
```

The local and automatic paths verify the same digest. AnnData is read
directly without subsetting or normalization. The Papalexi loader returns
MuData with the original modality order and pulls the observation and
variable annotations onto its global axes, as in the pertpy entry point.
The bulk Burczynski example uses the original GEO SOFT matrix and Scanpy's
SOFT reader. Keep the `.soft.gz` suffix on local copies. Its feature names
can repeat.
For `smillie_2019`, pass the original `smillie_2019.h5ad.zip`. Diana checks
the archive digest and reads its `smillie_2019.h5ad` member. The pinned
Tian iPSC download URL returns 404 because it says `iPad`. Diana uses
the published `tian_2019_iPSC.h5ad`, which matches the upstream cache name.
The pinned mirror serves byte-identical contents for `dixit_2016_raw`
and `frangieh_2021_raw`. Both names retain their upstream filenames.
This match leaves the raw Dixit payload provenance unconfirmed.

## Cell line reference annotations

Use `alphadiana.analysis.cell_line_annotations` for published cell line
measurements. Automatic downloads use the frozen pertpy snapshots.
Pass `path` to read a local table in the same format. Install
`alphadiana[bio-cell-line-annotations]` for the loaders and correlation.
Include the `analysis` extra for plotting.

| Function | Sources and output |
| --- | --- |
| `annotate_cell_lines` | DepMap or CancerRxGene columns in `obs` |
| `annotate_bulk_rna` | Sanger or Broad expression in `obsm` |
| `annotate_protein_expression` | Sanger intensity or z-score in `obsm` |
| `annotate_gdsc_response` | GDSC1 or GDSC2 fitted log IC50 and AUC in `obs` |
| `annotate_prism_response` | PRISM fitted IC50, EC50 and AUC in `obs` |

Inspect available identifiers with `load_cell_line_reference` and
`lookup_cell_line_reference`. The lookup returns one match flag per
input ID, preserving order and duplicates. The join retains unmatched
rows as missing and keeps the observation index. A join with no matching
cell lines raises an error.
CancerRxGene has two stripped aliases that identify several lines.
Use `reference_id="Model ID"` with the matching query column when the
model IDs are known.

Use `correlate_cell_line_profiles` with observed and reference profiles
on the same ordered features. It returns separate Pearson coefficients
and p-values for observations with and without reference rows.
`plot_cell_line_correlation` shows paired values for selected matches.

## McFarland observed drug-response study

Install `alphadiana[bio-mcfarland-study]` on Python 3.13 or later with R and
Bioconductor edgeR. Use the published McFarland H5AD and the public DepMap,
CLUE, GDSC and Broad RNA tables. The following stages load the default verified
sources. Pass the corresponding `*_path` argument when using local copies.

```python
import scanpy as sc

from alphadiana.analysis.cell_line_annotations import plot_cell_line_correlation
from alphadiana.analysis.mcfarland_study import (
    annotate_mcfarland_cells,
    correlate_mcfarland_baselines,
    mcfarland_baseline_profiles,
    mcfarland_log_fold_changes,
    mcfarland_sensitivity_input,
    plot_mcfarland_baseline_regression,
    plot_mcfarland_sensitivity,
    plot_mcfarland_volcano,
    prepare_mcfarland_cells,
    regress_mcfarland_sensitivity,
)
from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset

cells = prepare_mcfarland_cells(load_pertpy_dataset("mcfarland_2020"))
annotate_mcfarland_cells(cells)
umaps = {
    field: sc.pl.umap(cells, color=field, show=False, return_fig=True)
    for field in ("perturbation", "OncotreeLineage", "moa", "ln_ic50_GDSC2")
}
gdsc_overlap = cells.obs[["ln_ic50_GDSC1", "ln_ic50_GDSC2"]].corr()
gdsc_coverage = cells.obs[["perturbation", "ln_ic50_GDSC2"]].drop_duplicates()["perturbation"].value_counts()
baseline = mcfarland_baseline_profiles(cells)
corr, pvalues, unmatched_corr, unmatched_pvalues = correlate_mcfarland_baselines(baseline)
matched_plot = plot_cell_line_correlation(baseline, corr, pvalues, include_unmatched=True)
pooled_plot = plot_mcfarland_baseline_regression(baseline)

log_fc = mcfarland_log_fold_changes(cells)
log_ic50, aligned = mcfarland_sensitivity_input(cells, log_fc, gdsc_dataset=2)
estimates = regress_mcfarland_sensitivity(log_ic50, aligned)
intercept_plot = plot_mcfarland_volcano(estimates, term="intercept")
slope_plot = plot_mcfarland_volcano(estimates, term="slope")
gene_plot = plot_mcfarland_sensitivity(log_ic50, aligned, gene="UBE2V2")
```

Preprocessing preserves `layers["raw_counts"]` for edgeR and calculates
the UMAP on normalized expression. The baseline stage aggregates observed
controls by cell line and aligns ENSEMBL features with the Broad table.
The edgeR step fits each cell line with at least 20 measured cells across
control and Dabrafenib. OLS uses the intersecting GDSC cell lines in the
edgeR table's order. Slope and intercept p-values receive separate
Benjamini–Hochberg adjustments. The single-gene plot uses the `UBE2V2`
label for the `UBE2V2` values analyzed in the original tutorial.

## Compound annotations

Install `alphadiana[bio-compound-annotations]` for live PubChem lookups.

```python
from alphadiana.analysis.compound_annotations import annotate_compounds, lookup_compounds

reference = lookup_compounds(["aspirin", "caffeine"])
annotated = annotate_compounds(cells, query_id="compound_cid", by="cid", copy=True)
```

The result keeps the request order and duplicates and contains `pubchem_name`,
`pubchem_ID` and `smiles`. A missing record yields missing values. Annotation
preserves existing observation columns and raises when no identifier matches.
Use `verbosity` to control how many unmatched identifiers appear in the log.
PubChem updates its catalog, so save the lookup table for a reproducible run.

## Cell Line Ontology and human Ensembl lookup

Install `alphadiana[bio-reference-ontologies]` in Python 3.12. Use the returned
Bionty objects to inspect and search these public reference releases.

```python
from alphadiana.analysis.reference_ontologies import load_reference_ontology

cell_lines = load_reference_ontology("cell_line")
labels = cells.obs["cell lines"]
report = cell_lines.inspect(labels, field=cell_lines.name, return_df=True)
jurkat = cell_lines.lookup().jurkat_cell
corrected_labels = labels.replace({"JURKAT": jurkat.name})
corrected_report = cell_lines.inspect(corrected_labels, field=cell_lines.name, return_df=True)
matches = cell_lines.search("JURKAT")

genes = load_reference_ontology("human_gene")
gene_report = genes.inspect(cells.var_names, genes.ensembl_gene_id, return_df=True)
```

These calls select CLO 2022-03-21 and human Ensembl release-110. Bionty
connects to the public `bionty-assets` S3 bucket when opening either release,
including when a local table already exists. The Python 3.12 extra pins the
search dependencies that reproduce the saved `__agg__`, `__ratio__` and first
five JURKAT matches. Search results on other Python versions follow the
installed provider.

## Perturbation spaces

Install `alphadiana[bio-perturbation-space]` to use
`alphadiana.analysis.perturbation_spaces`.

| Function | Representation |
| --- | --- |
| `embedding_space` | External vectors aligned to the observed labels |
| `centroid_space` | Observed cells nearest the mean of each condition |
| `distance_space` | Pairwise distances in both `X` and `obsp["distances"]` |
| `logistic_regression_space` | One-vs-rest coefficients and held-out accuracy |

Pass the result to `cluster_space` for K-Means or HDBSCAN.
`evaluate_space_clustering` computes NMI and ARI from the fitted labels
and silhouette width from the reference labels, following pertpy.
`plot_space_similarity` plots the saved distances or computes them from
the selected coordinates.

`alphadiana.analysis.perturbation_comparison` compares fixed observed
and estimated profiles by normalized classification accuracy or
nearest-neighbor label proportions. It accepts dense and sparse matrices.
Choose a neighbor count that fits the indexed profiles. Requests with
missing neighbors raise an error.

### MLP classifier space

Install `alphadiana[bio-mlp-space]` with Python 3.12 or later to train the
JAX and Flax classifier.
Pass observed cells and the observation column containing their class labels.

```python
from alphadiana.analysis.mlp_classifier_space import mlp_classifier_space

profiles = mlp_classifier_space(cells, target_col="perturbation", seed=42)
```

Choose `layer_key` or `embedding_key` to fit a stored representation. Diana
uses `.X` by default. The function returns one row per observed label and
averages the penultimate hidden activations within that label. Constant
observation metadata follows its label. Reduce `batch_size` for small studies
so every training epoch has at least one batch.

## Norman observed screen study

Install `alphadiana[bio-norman-study]` with Python 3.13 or later. Load the
published Norman H5AD and preserve the original observation order through the
signature and class analysis. The full-data silhouettes may take several minutes.

```python
import scanpy as sc

from alphadiana.analysis.mixscape import Mixscape
from alphadiana.analysis.norman_study import (
    annotate_norman_programmes,
    norman_classifier_embedding,
    norman_silhouettes,
    plot_norman_classes,
    prepare_norman_cells,
    score_norman_cells,
    transfer_norman_programmes,
)
from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset

cells = prepare_norman_cells(load_pertpy_dataset("norman_2019"))
before = {
    field: sc.pl.umap(cells, color=field, show=False, return_fig=True)
    for field in ("perturbation_name", "phase")
}
signatures = score_norman_cells(cells, random_state=42)
phase = sc.pl.umap(signatures, color="phase", show=False, return_fig=True)
scores = Mixscape().plot_perturbscore(
    cells, "guide_ids", "IGDCC3,TGFBR2", return_fig=True
)
class_counts = plot_norman_classes(cells)
after = {
    field: sc.pl.umap(cells, color=field, show=False, return_fig=True)
    for field in ("mixscape_class_global", "perturbed_cleaned")
}
silhouettes = norman_silhouettes(cells, signatures)
annotate_norman_programmes(cells)

profiles = norman_classifier_embedding(cells)
original = sc.pl.umap(profiles, color="gene_programme", show=False, return_fig=True)
transfer_norman_programmes(profiles, keep_unresolved=False)
transferred = sc.pl.umap(profiles, color="gene_programme", show=False, return_fig=True)
```

The classifier excludes NP observations and retains the notebook's original
architecture and five-epoch limit. Label transfer uses the fitted
connectivity graph and stores the entropy in
`profiles.obs["perturbation_transfer_uncertainty"]`. Transferred classes are
imputed labels. The example reproduces pertpy's first-label choice when all
known neighbors have zero weight. Uncertainty is missing for those profiles.
Call `transfer_norman_programmes(profiles)` to keep their `Unknown` labels.
Use `nearest_perturbations` to rank distances between observed profiles.

## Mixscape and Mixscale on observed screens

Install `alphadiana[bio-perturbation-efficacy]` with Python 3.13 or later.
Use the recorded labels and replicate IDs from the observed experiment.
The nearest-control signature expects normalized, log-transformed expression.

```python
from alphadiana.analysis.mixscape import Mixscape
from alphadiana.analysis.mixscale import Mixscale

mixscape = Mixscape()
mixscape.perturbation_signature(
    cells, pert_key="perturbation", control="NT", split_by="replicate",
    random_state=42,
)
mixscape.mixscape(cells, pert_key="gene_target", control="NT")
mixscape.lda(cells, pert_key="gene_target", control="NT")
Mixscale().mixscale(cells, pert_key="gene_target", control="NT")
figure = mixscape.plot_lda(cells, control="NT", return_fig=True)
```

The signature is stored in `layers["X_pert"]`. Mixscape stores discrete
classes and posteriors in `obs`, and the projection and LDA inputs in
`uns`. Mixscale stores continuous scores in `obs["mixscale_score"]`,
with per-target projections and marker lists in `uns`. Projection keys use string
labels so they can be saved in H5AD. The code escapes slashes as `%2F`,
literal percent signs as `%25`, null characters as `%00`, and an empty key as
`%`. Dot-only keys `.` and `..` use `%2E` for each dot. Mixscape records
whether it escaped keys so the density plot also reads raw keys from pertpy.
Mixscale preserves original feature names in its projection tables; the AnnData
writer requires HDF5-compatible names for those table columns.
Mixscape includes class proportions, score density, heatmap, violin,
and LDA plots. The numerical methods update the supplied AnnData
by default. Pass `copy=True` to return a separate object.

## CINEMA-OT treatment effect analysis

Install `alphadiana[bio-cinemaot]` with Python 3.13 or later. Use an
observed AnnData with a control label and a fitted cell embedding.

```python
from alphadiana.analysis.cinemaot import Cinemaot

model = Cinemaot()
effects = model.causaleffect(cells, pert_key="condition", control="control", return_matching=True)
```

The call writes the confounder representation to `cells.obsm["cf"]`.
The returned AnnData keeps treated cells in their original order. It
stores treatment effects in `.X`, their embedding in `obsm["X_embedding"]`,
and the optional transport matrix in `obsm["ot"]`. Use
`causaleffect_weighted` to match observed cells after stratified resampling.
Unpack it as `resampled_cells, effects` and use the resampled cells in later
aggregation and plots.
`generate_pseudobulk` summarizes the fitted response and confounder groups.
Use `plot_vis_matching` to inspect how the control cell groups contribute
to the response groups.

## Group profile distances

```python
from alphadiana.analysis.group_distances import GroupDistance

distance = GroupDistance("pearson_distance", layer_key="log_expression")
pairwise = distance.pairwise(cells, groupby="condition")
means, variances = distance.onesided_distances(
    cells, groupby="condition", selected_group="control", bootstrap=True, random_state=42,
)
```

The supported metrics are `euclidean`, `root_mean_squared_error`, `mse`,
`mean_absolute_error`, `pearson_distance`, `spearman_distance`,
`kendalltau_distance`, `cosine_distance`, `r2_distance`, and `mahalanobis`.
Upstream treats `root_mean_squared_error` as an alias for the Euclidean
norm. Pass `agg_fct` to replace the default column mean. A distance object
also accepts two cell matrices directly or through its `bootstrap` method.

By default groups retain first observation order. Supply `groups` to choose
their order explicitly. In a pairwise table the upper triangle is computed
and mirrored. In a one-sided result each requested group is the first
argument and the selected group is the second. The direction matters for
R² and Mahalanobis. Bootstrap independently resamples each group with
replacement at its original size and returns a population variance.

### Cell-pair metrics

`GroupDistance("edistance")` and `GroupDistance("mean_pairwise")` also accept
two cell matrices or an AnnData object with group labels. Energy distance
reuses within-group Euclidean means for ordinary pairwise and one-sided
calls. `mean_pairwise` uses the mean of all cross-group cell distances.

Group bootstrap for either metric uses the cached cell-to-cell matrix.
`mean_pairwise` also uses the cache without bootstrap. These paths create
the matrix in `adata.obsp` when absent. You can call
`precompute_distances(adata, n_jobs=1)` to create it explicitly.
The cache requires memory proportional to the square of the cell count.
Use `distance.precomputed_key` to locate the cache. Diana includes the
matrix namespace, name, and metric in its key so they cannot share a cache
entry. Recompute the cache if you replace the input matrix. Set
`cell_wise_metric` for the cached cell-to-cell metric. Direct
matrix calls default to Euclidean distance. For a direct `mean_pairwise`
call or bootstrap, pass `metric` and any options for that metric.

The group bootstrap returns zero on the pairwise diagonal and for the
selected group in one-sided comparisons. Direct `bootstrap(left, right)`
resamples both matrices, including when they refer to the same group.

### Distribution and classifier distances

Use `GroupDistance` with `mmd`, `sym_kldiv`, `t_test`, `ks_test`, `nb_ll`,
`mean_var_distribution`, `classifier_proba`, or `classifier_cp`. The t-test
distance averages absolute feature-wise Welch statistics. `nb_ll` fits the
left group and evaluates the right group on raw non-negative integer
counts. For `mmd`, pass `kernel="linear"`, `"rbf"`, or `"poly"`.
The optional `gamma` and `degree` control the nonlinear kernels. MMD reuses
within-group kernel means for ordinary pairwise and one-sided calls.

`classifier_proba` follows pertpy's unseeded 20% holdout from the right
group. `classifier_cp` only supports one-sided comparisons without
bootstrap. It trains on `adata.X` from all groups except the reference,
even when the requested result includes only a subset of those groups.
The KS statistic treats infinities as CDF endpoints and propagates NaN
in scalar comparisons, following the pinned implementation.

### Wasserstein distance

Install `alphadiana[bio-optimal-transport]` and select
`GroupDistance("wasserstein")` for scalar, pairwise, one-sided, and
bootstrap calculations. This uses the regularized OTT-JAX Sinkhorn cost.
The epsilon scale comes from the population standard deviation of the
unpadded squared Euclidean cost, and padded observations have zero mass.
When the solver produces a non-finite transport cost, the result is
`1.0`, following the pinned reference.

## Energy-distance permutation test

Use an AnnData object with cell coordinates in `obsm["X_pca"]` and labels in
`obs["perturbation"]`. Pass `obsm_key` or `layer_key` to select another
matrix. Set `groupby` to use another label column. The non-bootstrap
`pairwise_energy_distance` API accepts the same matrix selection.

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

### Permutation tests for other distance metrics

```python
from alphadiana.analysis.group_distance_permutation import permutation_test_group_distance
from alphadiana.analysis.group_distances import GroupDistance

result = permutation_test_group_distance(
    adata, distance=GroupDistance("ks_test"), groupby="perturbation",
    contrast="control", n_perms=1000, random_state=42,
)
```

The default uses precomputed cell distances for `edistance` and
`mean_pairwise` and direct cell comparisons for the other scalar metrics.
For cached tests, set `cell_wise_metric` on the distance object. Tests
retain first-observed group order and include the reference row's
floor p-value in the correction family. The reference row is then reported
as distance 0 and p-values 1. A seed controls the label permutations.
The classifier holdout has its own unseeded draws.

To score observed and predicted matrices, call
`GroupDistance.compare_distance(perturbed, predicted, control)`. The
score is distance to the observed perturbation divided by distance to
control. In `mode="scaled"`, fit the scaler to control or the combined
observed groups and transform the observed perturbation and prediction.

## Evaluate saved expression predictions

Install `alphadiana[bio-expression-predictions]` with Python 3.12 or later.
Place saved predictions,
observed perturbations, and controls in one AnnData on the same expression
scale and ordered genes. Record the cell type and condition for every row.

```python
from alphadiana.analysis.expression_predictions import (
    evaluate_expression_predictions,
    expression_regression,
    plot_expression_prediction_scores,
    plot_expression_regression,
)

scores = evaluate_expression_predictions(
    cells, cell_type_key="cell_type", condition_key="condition",
    control="control", perturbed="perturbed", predictions=["predicted"],
)
swarm = plot_expression_prediction_scores(scores, metric="scaled_energy_distance")

cd4 = cells[cells.obs["cell_type"] == "CD4 T cells"]
profiles, r_squared = expression_regression(
    cd4, condition_key="condition", predicted="predicted", observed="perturbed",
    selected_genes=differential_genes[:100],
)
regression = plot_expression_regression(
    profiles, r_squared, highlighted_genes=differential_genes[:10],
)
```

The score table includes scaled energy distance and the mean–variance
distribution distance for each cell type and prediction condition. The
regression uses per-gene means by default. Choose `statistic="variance"`
to compare per-gene variances. Pass a third condition as `comparison` to
overlay its variance on the same plot. The regression returns squared correlations
for all genes and, if supplied, the selected feature list. For the scGen
tutorial, use the original held-out CD4 prediction matrix with the observed
Kang conditions. The original notebook passes its full differential ranking
for the second score and highlights only the first ten genes. The tutorial
commit does not include the saved CD4 prediction matrix or checkpoint.

The archived expression-evaluation notebook names `compare_dist` and
`mean_var_distn`. In pertpy 1.5.1 these are
`Distance("edistance").compare_distance(..., mode="scaled")` and
`Distance("mean_var_distribution")`. The score comparison uses those 1.5.1
methods with the notebook's original seeded input.

## Fixed-effect differential expression

Use an AnnData object with one observation per sample. Choose the expression
scale before fitting. Set `layer` to select a dense or sparse expression layer
and `mask` to select a Boolean column in `var`.

To aggregate cells by sample first, install the `bio-pseudobulk` extra and
call `aggregate_pseudobulk` from `alphadiana.analysis.pseudobulk`. It uses
the Scanpy 1.13 aggregation backend from the pinned pertpy release and
requires Python 3.13 or later.

```python
from alphadiana.analysis.pseudobulk import aggregate_pseudobulk

by_sample = aggregate_pseudobulk(
    cells, target_col="sample", groups_col="cell_type", layer_key="counts",
)
```

The result has one observation per observed sample and cell-type combination.
It retains the chosen aggregation in both `.X` and its named layer, and keeps
metadata that is constant within every group. Use a row subset appropriate
to your sample-level design before fitting.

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
Other distance metrics and additional DE backends
are tracked in [#262](https://github.com/tmlr-group/AlphaDiana/issues/262).

### GLM and random-intercept expression models

Use `fit_statsmodels_expression` with a Statsmodels class and its
constructor options, such as `regression_model=sm.GLM` with
`family=sm.families.NegativeBinomial(alpha=1)`. It fits one model
per selected feature. Set `n_jobs` to parallelize this path.

For a linear mixed model, use a single random intercept in the formula,
such as `~condition + (1 | donor)`. The fit uses REML and tests the
fixed-effect contrasts using Satterthwaite degrees of freedom. Contrast
results use the same schema as OLS, with undefined results retained for
degenerate feature fits. The GLM and mixed-model fit objects expose per-feature
`models` for diagnostics. Mixed-model diagnostics fit individual
Statsmodels MixedLM objects upon access, while the result table uses
Satterthwaite tests. A fixed-effect design with no additional model
options reuses Diana's fixed-effect OLS entry point.

## PyDESeq2 differential expression

Install `alphadiana[bio-pydeseq2]` on Python 3.12 or later and call
`fit_pydeseq2_expression` on sample-level counts. Use `layer` to select raw counts and `mask` for a
Boolean column in `adata.var`. Pass a formula or a sample-aligned design
matrix. The fit retains the PyDESeq2 dataset and reuses it for each Wald
contrast.

```python
from alphadiana.analysis.expression_pydeseq2 import fit_pydeseq2_expression

fit = fit_pydeseq2_expression(counts, design="~ batch + condition", n_cpus=1)
treated = fit.contrast(column="condition", baseline="control", group_to_compare="treated")
table = fit.test_contrasts({"treated": treated})
figure = fit.plot_disp_ests(return_fig=True)
```

Rows are ordered by p-value within each contrast. The table retains
`baseMean`, `lfcSE`, and `stat` alongside `variable`, `log_fc`,
`p_value`, `adj_p_value`, and `contrast`. PyDESeq2 controls Cook's
filtering and independent filtering. Pass `lfc_shrink` with a coefficient
name to request apeGLM shrinkage. Formula designs also expose `fit.cond`
for building arbitrary condition vectors. Use a separate environment
from `bio-clustering` because PyDESeq2 0.6 requires pandas 2.3 or later
and that extra pins pandas 2.2.3.

## EdgeR differential expression

Install `alphadiana[bio-edger]` with a working R installation and add
`edgeR` through Bioconductor. Call `fit_edger_expression` on sample
count data with a formula or sample-aligned matrix. The engine runs
`DGEList`, `calcNormFactors`, `estimateDisp`, and `glmQLFit`.
Pass additional `glmQLFit` arguments to the fitting function.

```python
from alphadiana.analysis.expression_edger import fit_edger_expression

fit = fit_edger_expression(counts, design="~ batch + condition", layer="counts")
treated = fit.contrast(column="condition", baseline="control", group_to_compare="treated")
table = fit.test_contrasts({"treated": treated})
```

Each contrast uses `glmQLFTest` and returns the complete `topTags`
table ordered by p-value with Benjamini–Hochberg correction. Floats within
`1e-6` of an integer retain their original values, as in pertpy. The result
contains `variable`, `log_fc`, `logCPM`, `F`, `p_value`,
`adj_p_value`, and `contrast`. Pass a Boolean `mask` column in
`adata.var` to select features before fitting.

## Paired and unpaired differential expression

Install the `bio-expression-tests` extra and call `compare_expression_groups`
on sample-level profiles. For a paired test, provide one observation from
each condition per sample ID. Diana raises an error if any pair ID is missing.
The pinned pertpy version can silently omit those observations. Diana also
raises an error if a requested group has no observations.

```python
from alphadiana.analysis.expression_tests import compare_expression_groups

results = compare_expression_groups(
    samples,
    method="t_test",
    column="condition",
    baseline="control",
    groups_to_compare="treated",
    paired_by="donor",
    layer="expression",
)
```

Use `method="wilcoxon"` for the signed-rank test (paired) or Mann–Whitney U
(unpaired), and `method="permutation"` for permutations. With permutations,
set `n_permutations` and pass `test_kwargs={"rng": 42}` for reproducibility
across `n_jobs`. Omit `paired_by` for an unpaired test. Set `mask` to a
Boolean column in `samples.var` to restrict the tested variables.

The statistic receives the baseline first. `log_fc` reports log2 of the
comparison mean minus log2 of the baseline mean. The permutation statistic
uses a pseudocount by default. Benjamini–Hochberg correction covers the
non-NaN p-values across all comparisons in the call. As in the pinned pertpy
revision, the optimized default unpaired Mann–Whitney test returns NaN for
all-equal columns when both groups have more than eight observations.

## Gene-set overrepresentation

Use `gene_set_overrepresentation` with an AnnData object that already has
Scanpy's `rank_genes_groups` results and a named collection of gene sets.

```python
from alphadiana.analysis.gene_set_enrichment import gene_set_overrepresentation

tables = gene_set_overrepresentation(
    cells,
    gene_sets={"example_set": ["CD3D", "CD3E"]},
    direction="up",
    corr_method="benjamini-hochberg",
)
```

The function tests enrichment among significant markers in each cluster.
It intersects the input gene sets with the measured gene universe and
returns a separate corrected table for each cluster. To select categories
from a nested collection, pass `nested=True` and `categories`. If no supplied
set overlaps the measured genes, the function returns an empty table for
each cluster. Compute marker ranks on the same feature universe as
`adata.var_names`. If `adata.raw` contains additional genes, set
`use_raw=False` when computing ranks. Diana rejects ranks known to use a different raw
universe or with significant markers outside the measured universe.

## Ranked gene-set enrichment

Install `alphadiana[bio-gsea]` and supply a named gene-set collection. Compute
marker scores with Scanpy's `rank_genes_groups` before running enrichment.

```python
from alphadiana.analysis.gene_set_enrichment import (
    gene_set_enrichment,
    plot_gene_set_enrichment,
)

tables = gene_set_enrichment(cells, gene_sets=gene_sets)
figures = plot_gene_set_enrichment(cells, tables, n=5)
```

Each table contains the enrichment score, normalized score, p-value, Sidak
and BH adjustments, matched set size, and leading-edge genes reported by
blitzGSEA. The engine uses the saved marker scores in each cluster.
Pass `absolute=True` to rank their magnitudes. Use `nested=True` and
`categories` to select sets from categories. If a set appears in more than
one selected category, the first category supplies its gene list.

The function saves the selected sets and plotting signatures in
`cells.uns["pertpy_enrichment_gsea"]`. Use `key_added` and the matching `key`
to retain more than one analysis. The plotting function returns Matplotlib
figures keyed by cluster and draws up to the available number of results.
Pass `show=True` to display them.

### Default ChEMBL gene sets

Both functions use the scverse ChEMBL catalog when `gene_sets` is omitted.
Install `alphadiana[bio-enrichment-data]` for the automatic catalog download.
The `bio-gsea` extra includes it. Use `categories` to select one or more
ChEMBL catalog groups. The cache verifies the pinned SHA-256 before
reading the catalog. For an offline run, load a copy of the catalog with
`load_chembl_gene_sets(path)` and pass it as `gene_sets` with `nested=True`.

### Per-cell gene-set scores

Use `score_gene_sets` with log-normalized expression in `X` or a layer.
It computes a measured-gene mean or subtracts a seeded background profile
with `method="seurat"`. Use the default ChEMBL catalog or pass flat or
nested gene sets. The result is saved on the cell axis in `obsm`, so it
follows cell selection and H5AD round trips. Matched and full gene lists
are saved in `uns` under the same key.

```python
from alphadiana.analysis.gene_set_scores import plot_gene_set_scores, score_gene_sets

scores = score_gene_sets(cells, categories=["B01", "L01"], method="seurat")
plot = plot_gene_set_scores(cells, groupby="cell_type", categories=["B01", "L01"])
```

Install `alphadiana[bio-enrichment-data,bio-milo-plots]` for the default
catalog and Scanpy dotplot. You can also provide a nested mapping of
categories to gene sets to group the saved score columns for plotting.

#### DGIdb and PharmGKB

`load_drug_interactions` reads the source interaction table.
`load_interaction_gene_sets` groups the rows into named gene sets for
`score_gene_sets(..., nested=True)`. Both accept a local source file.
Their automatic downloads verify the same frozen public assets used to
check parity with pertpy 1.5.1. Missing gene names remain in the input table
and are omitted from the derived gene lists.

Pass `source="dgidb"` or `source="pharmgkb"` to `plot_gene_set_scores`
to group existing score columns by label. DGIdb defaults to
`interaction_type` and PharmGKB defaults to `Type` (`Chemical` or
`Disease`). Set `category_name` to select another source column. Category
labels are text, including numeric categories. Missing category values
appear under `Unknown/Other`. A label shared by several categories
displays the same saved score in each one.

The PharmGKB adapter keeps gene-to-chemical and gene-to-disease
associations and excludes rows marked `not associated`. The source data
is attributed to [PharmGKB](https://www.pharmgkb.org/page/citingPharmgkb)
under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

#### Annotation and reference signatures

`annotate_drug_genes` adds reported compound labels to `var["compounds"]`
for ChEMBL, DGIdb, or PharmGKB. PharmGKB also adds `var["diseases"]`.
Use `lookup_drug_annotations` to check gene or label membership.
Both preserve the supplied identifier order and accept local sources.

`annotate_mechanism_of_action` matches CLUE perturbagen names without
case sensitivity. It can check a target column and mask annotations for
unconfirmed targets. Confirmation follows pertpy's substring comparison
against the reported target field. Missing targets are unconfirmed.
Existing observation columns and their order are preserved.

Install `alphadiana[bio-cytokine-annotations]` to read the Human Cytokine
Dictionary. Pass the table from `load_cytokine_dictionary` to
`cytokine_gene_sets` to select a cell type, direction, effect size,
adjusted p-value, and the treatment of well-biased genes. The resulting
gene sets work with the enrichment and per-cell scoring functions above.

### Compare saved signed signatures

Use `signature_reversal` with measured effects relative to the matched
controls. Put one observed comparison on each AnnData row and the effect
for each gene in `X` or a named layer. Supply a signed query or separate
up and down gene names. The weighted connectivity calculation groups ties
and uses only the sign of the query effects. It counts hits and misses within
each rank before summing. The positive excursion wins equal magnitudes so
reordering tied genes cannot flip the sign. It stores the connectivity,
its negated score, rank, and matched genes for auditing.

## Milo neighborhood abundance

Compute a Scanpy neighbor graph on the cells with `scanpy.pp.neighbors`.
Set `neighbors_key` if you stored the graph under a named key. Milo samples
and refines neighborhood centers in the stored embedding selected by the graph.

```python
from alphadiana.analysis.milo_abundance import (
    count_milo_neighborhoods,
    fit_milo_abundance,
    make_milo_neighborhoods,
)

make_milo_neighborhoods(cells, prop=0.1, seed=0)
neighborhoods = count_milo_neighborhoods(cells, sample_col="sample_id")
results = fit_milo_abundance(cells, neighborhoods, design="~condition")
```

The membership matrix in `cells.obsm["nhoods"]` has cells as rows and
neighborhoods as columns. `neighborhoods.X` contains sparse counts with
biological replicates as rows. `neighborhoods.var` identifies each center
and its distance to the farthest recorded neighbor. Use sample IDs that
distinguish biological replicates. Each sample must have one value for
each model covariate.

The default solver uses `alphadiana[bio-milo-pydeseq2]` for dispersion estimation
and applies Milo's TMM normalization and likelihood ratio test. Select
`solver="edger"` to use `alphadiana[bio-edger]` with R, edgeR, limma and
statmod for the robust legacy quasi-likelihood F-test. A design term such
as `(1 | donor)` fits the negative binomial mixed model using the
`bio-statistics` extra. Pass `model_contrasts` for an explicit contrast
such as `conditionTreatment-conditionControl`.

The returned table and `neighborhoods.var` contain results in the original
neighborhood order. The `SpatialFDR` column uses the inverse center
distances as weights. A neighborhood with no cells in the fitted samples
keeps its row with missing test statistics and `SpatialFDR` set to 1.

### Milo figure data

Install `alphadiana[bio-milo-plots]` to render the figures with Scanpy 1.13
and Python 3.13 or newer. Use a separate environment from `bio-clustering`.
Compute UMAP on the cell-level graph, then store the neighborhood overlap graph.

```python
from alphadiana.analysis.milo_visualization import (
    annotate_milo_neighborhoods,
    build_milo_neighborhood_graph,
    milo_abundance_plot_data,
    plot_milo_abundance_graph,
)

annotate_milo_neighborhoods(cells, neighborhoods, annotation="cell_type")
build_milo_neighborhood_graph(cells, neighborhoods, basis="X_umap")
plot_data = milo_abundance_plot_data(neighborhoods, padj_threshold=0.1)
figure = plot_milo_abundance_graph(neighborhoods, plot_edges=True)
```

Categorical annotations store cell-type proportions and the most common
type for each neighborhood. For numeric annotations, use
`annotate_milo_neighborhoods_continuous` to store neighborhood means.
Use `plot_milo_annotation_graph` to color the graph by a category,
`plot_milo_abundance_by_annotation` to compare fold changes between
annotations, and `plot_milo_counts` to show counts by sample condition.
Use `plot_milo_neighborhood(cells, 0)` to view membership in a single
neighborhood on the cell embedding. The index selects a column of
`cells.obsm["nhoods"]`. Membership labels are local to the figure. Pass
`save` a file path to export the figure.
Pass `cells=cells` to `plot_milo_abundance_by_annotation` to reuse the
stored Scanpy palette. `milo_count_plot_data` returns `sample_id`,
`condition`, `n_cells`, and `log_n_cells` for the count plot.

### Milo neighborhood groups and markers

Install `alphadiana[bio-milo-groups]` for Louvain clustering and Scanpy
aggregation. Install `bio-milo-pydeseq2` for the default expression solver
or `bio-edger` with R and edgeR for the edgeR solver.

```python
from alphadiana.analysis.milo_groups import (
    annotate_milo_cells_from_groups,
    find_milo_group_markers,
    group_milo_neighborhoods,
)

groups = group_milo_neighborhoods(neighborhoods, da_fdr=0.1, overlap=3)
annotate_milo_cells_from_groups(cells, neighborhoods, min_nhoods=1)
markers = find_milo_group_markers(cells, sample_col="sample_id", layer="counts")
```

Grouping uses the stored overlap graph. By default, Louvain cannot join a
pair of significantly enriched neighborhoods with opposite fold-change
signs through their direct edge. Set `max_lfc_delta` to filter edges by
fold-change difference and `subset_nhoods` to cluster selected neighborhoods.
The cell annotation uses the most frequent group among labeled memberships.
The marker test sums raw counts per sample and group before contrasting each
group with the rest. Supply `baseline` and `group_to_compare` for one contrast.

Use `add_milo_sample_covariates` to copy constant metadata to the sample
axis. Use `add_milo_neighborhood_expression` to save the neighborhood
mean of each feature in `varm["expr"]` or `varm["expr_<layer>"]`. Columns
follow `cells.var_names`.

### Test gene expression within neighborhoods

Install `alphadiana[bio-pseudobulk,bio-statistics]` and add
`bio-pydeseq2` for the default test. Use the same cell and neighborhood
AnnData objects as for the abundance test.

```python
from alphadiana.analysis.milo_expression import fit_milo_neighborhood_expression
from alphadiana.analysis.milo_visualization import plot_milo_expression_graph

result = fit_milo_neighborhood_expression(
    cells, neighborhoods, design="~condition",
    column="condition", baseline="control", group_to_compare="treated",
    layer="counts", subset_nhoods=[0, 1, 2],
)
figure = plot_milo_expression_graph(neighborhoods, result, gene="CD4")
```

Each tested neighborhood supplies one pseudobulk per retained sample.
The default solver runs the PyDESeq2 Wald test. `solver="statsmodels"`
defaults to a negative-binomial GLM with a log-library-size offset.
Rows include per-neighborhood BH and per-gene spatial FDR.
Skipped neighborhoods and filtered genes retain rows with missing statistics.
Build the Milo graph before plotting the results.

## scCODA cell-type composition

Install `alphadiana[bio-sccoda]` on Python 3.12 or newer. Aggregate observed
cell labels by biological sample or supply an existing sample-by-cell-type
AnnData with sample covariates in `obs`.

```python
from alphadiana.analysis.cell_type_composition import count_cell_types, prepare_sccoda
from alphadiana.analysis.sccoda import credible_sccoda_effects, fit_sccoda, summarize_sccoda

counts = count_cell_types(
    cells, cell_type="cell_type", sample="sample_id", covariate_obs=["condition"]
)
prepared = prepare_sccoda(counts, formula="condition", reference_cell_type="automatic")
fitted = fit_sccoda(prepared, num_warmup=1000, num_samples=10000, seed=42)
intercepts, effects = summarize_sccoda(fitted, est_fdr=0.05)
credible = credible_sccoda_effects(fitted)
```

Preparation applies the pertpy reference rule, removes the first Patsy
design column, and replaces zero counts with 0.5. The fitter uses NumPyro
NUTS by default. Use `algorithm="HMC"` for Hamiltonian Monte Carlo.
Both functions return a copy. The fitted object stores sampler state and
diagnostics in `uns["scCODA_params"]` and cell-type tables in `varm`.

`update_sccoda_effects` changes the saved expected FDR and effect tables
using the existing draws. `sccoda_arviz` reconstructs labeled posterior
draws and can compute prior and posterior predictive groups.

## Zhang treatment and composition study

Install `alphadiana[bio-zhang-study]` with Python 3.13 or later.
The case study reproduces the tumor response cohorts, log-normalized PCA,
UMAP, treatment group distances, and scCODA comparisons from the published
Zhang notebook.

```python
from alphadiana.analysis.composition_visualization import (
    plot_composition_boxplots,
    plot_composition_effects,
)
from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset
from alphadiana.analysis.zhang_study import (
    fit_zhang_composition,
    plot_zhang_distances,
    plot_zhang_umaps,
    prepare_zhang_cells,
    prepare_zhang_composition,
    zhang_group_distances,
    zhang_treatment_cohorts,
)

import pandas as pd

cells = prepare_zhang_cells(load_pertpy_dataset("zhang_2021"))
umaps = plot_zhang_umaps(cells)
heatmaps = plot_zhang_distances(zhang_group_distances(cells))
baseline = prepare_zhang_composition(cells)
reference_plot = plot_composition_boxplots(baseline, feature="Group", figsize=(25, 5), dpi=200)
cohorts = zhang_treatment_cohorts(cells)
effect_tables = {}
effect_figures = {}
for treatment, cohort in cohorts.items():
    contrasts = []
    for reference in cohort.obs["Group"].unique():
        fitted, credible = fit_zhang_composition(cohort, reference_group=reference)
        contrasts.append(credible)
        if not credible.empty:
            figure = plot_composition_effects(fitted)
            figure.set_size_inches(12, 4)
            effect_figures[treatment, reference] = figure
    effect_tables[treatment] = pd.concat(contrasts)

credible_effects_chemo = effect_tables["Chemo"]
credible_effects_chemo_pdl1 = effect_tables["Anti-PD-L1+Chemo"]
```

The boxplot uses an automatic reference cell type. For each of the two
treatments, use every observed `Group` value as the reference for a
separate fit. The treatment contrasts fix `t_mono-FCN1` as the reference
cell type. Each fit uses 1,000 warmup steps and 10,000 NUTS samples with
seed 0, then extracts effects at FDR 0.1. When comparing the effect
figures in separate processes, set the same `PYTHONHASHSEED` before
startup. The pinned faceted plot uses set iteration before sorting
and can change cell-type order when some covariates have no effects.

## tascCODA lineage-aware composition

Install `alphadiana[bio-tasccoda]` to use the NumPyro composition sampler
with an ETE tree. Supply a sample-by-cell-type AnnData and a lineage whose
leaves cover all cell-type names.

```python
from alphadiana.analysis.tasccoda import (
    credible_tasccoda_effects,
    fit_tasccoda,
    prepare_tasccoda,
    summarize_tasccoda,
)

prepared = prepare_tasccoda(
    counts, formula="Health",
    lineage_levels=["Major_l1", "Major_l2", "Major_l3", "Major_l4", "Cluster"],
    phi=0, theta=0.3,
)
fitted = fit_tasccoda(prepared, num_warmup=100, num_samples=1000, seed=42)
intercepts, cell_effects, node_effects = summarize_tasccoda(fitted)
credible = credible_tasccoda_effects(fitted)
```

The model keeps the count matrix's cell-type order. The ancestor matrix
excludes the root and collapses nodes with one child. The reference leaf
and its ancestors have zero effect. Each node's spike-and-slab threshold
determines credibility. Use `update_tasccoda_effects` to change the saved
credible intervals without resampling.

Pass `tree` for named Newick or an ETE tree. Use
`tasccoda_tree_from_lineage` with cell observations or
`tasccoda_tree_from_dendrogram` with a saved Scanpy dendrogram.
`tasccoda_arviz` reconstructs the labeled posterior and diagnostics.
The fitted AnnData stores the collapsed tree as Newick and can be
saved to H5AD.


## Augur cell-type prioritization

Install `alphadiana[bio-augur]` with Python 3.13 or later. Prepare an observed
expression matrix with a cell type and condition column.

```python
from alphadiana.analysis.augur import Augur

augur = Augur("random_forest_classifier")
loaded = augur.load(cells, cell_type_col="cell_type", label_col="condition")
adata, results = augur.predict(loaded, random_state=41)
figure = augur.plot_lollipop(results, return_fig=True)
```

`predict` writes the per-cell score to `obs["augur_score"]` and returns
the summary metrics, fold scores and feature importances. Use
`select_variance_features=False` for the highly variable gene route.
`load` encodes text labels for classification. Set `layer` to fit the model
on a named AnnData layer. Both cases extend the pinned pertpy input handling.
Use a numeric label for regression.
The returned AnnData contains nested per-resample records. To write H5AD,
remove `adata.uns["augurpy_results"]` first and save the result tables separately.
For two condition comparisons, run each contrast and its corresponding
`augur_mode="permute"` background. Pass the four results to
`predict_differential_prioritization` for the difference, empirical
p-value and adjusted p-value by cell type.

## Composition figures

Install `alphadiana[bio-composition-plots]` to render sample proportions,
cell-type boxplots, prevalence and dispersion, and saved composition effects.
The count figures take the sample-level AnnData before model preparation.
Plot effects from the fitted scCODA or tascCODA AnnData.

```python
from alphadiana.analysis.composition_visualization import (
    composition_stack_data,
    plot_composition_boxplots,
    plot_composition_effects,
)

proportions = composition_stack_data(counts, feature="condition")
boxes = plot_composition_boxplots(counts, feature="condition", add_dots=True)
effects = plot_composition_effects(fitted, plot_facets=True)
```

Use `composition_boxplot_data`, `composition_dispersion_data`, or
`composition_effect_plot_data` to obtain the tables used in the figures.
Count boxplots support proportion, raw counts, natural log, and base-ten
log. The log scales substitute 0.5 for zero counts before taking the log.


### Lineage trees and composition UMAPs

Install `alphadiana[bio-tasccoda-tree-plots]` to render fitted trees with ETE
and Qt. Set `QT_QPA_PLATFORM=offscreen` when rendering on a headless host.
Call `plot_tasccoda_tree` to draw the saved lineage or supply a separate
named Newick or ETE tree. Use `tasccoda_tree_effect_data` for the saved
node and leaf effects in postorder. A tree override can change the plotted
leaf order and branch distances. An unobserved leaf keeps its position
and has no fitted cell-type effect.

```python
from alphadiana.analysis.tasccoda_visualization import (
    plot_composition_effect_umap,
    plot_tasccoda_tree_effects,
)

plot_tasccoda_tree_effects(fitted, covariate="Health[T.Inflamed]", save="effects.png")
figure = plot_composition_effect_umap(
    cells, fitted, cluster_key="cell_type", covariates="Health[T.Inflamed]",
    plot_credible=True,
)
```

For the UMAP, install `alphadiana[bio-milo-plots]` and provide the original
cell AnnData with a stored UMAP. `composition_effect_umap_data` returns the
mapped cell effects without modifying the cell or fitted objects.
To migrate a legacy ToyTree, install `toytree>=3,<4` and pass it as `tree`
to `prepare_tasccoda`. The fitter uses the named branches and the same axis
order as the Newick and ETE inputs.

## DIALOGUE multicellular programs

Install `alphadiana[bio-pseudobulk,bio-statistics]`. Provide processed cell
expression in `X`, PCA scores in `obsm["X_pca"]`, and observed sample,
cell-type, and quality columns.

```python
from alphadiana.analysis.dialogue import Dialogue

dialogue = Dialogue(
    celltype_key="cell.subtypes",
    sample_key="sample",
    cell_quality_key="cellQ",
    n_components=15,
)
dialogue.fit_programs(cells)
dialogue.test_celltype_pairs(cells)
dialogue.refine_scores(cells)
phenotype = dialogue.test_phenotype_association(cells, "pathology")
```

Use one configuration through all three stages. The first stage stores
the PCA weights, initial gene signatures, permutation and correlation
tables, and cell-level CCA scores. The second stores pairwise REML tests.
Refinement stores per-gene coefficients, refined signatures and
`obsm["X_dialogue"]`. The stages update the input AnnData and can be
resumed from an H5AD with the same observations and settings. The constructor
accepts the saved `uns["dialogue"]["params"]` as keyword arguments. Saved map
keys use percent encoding for slashes and percent signs. The lookup methods
accept the original cell-type names.
Use `get_program_genes` for stored signatures and
`find_extreme_score_genes` for Scanpy ranks that compare cells with high
and low program scores. For split violins and sample pair plots,
install `alphadiana[bio-distance]`.

## Observed dose responses

Install `alphadiana[bio-dose-response]` with Python 3.13 or later. Select an AnnData of observed
dose groups and label the measured controls before computing distances.

```python
from alphadiana.analysis.dose_response import (
    dose_response,
    fit_dose_response,
    plot_dose_response,
)

doses = dose_response(
    measured_cells,
    dose_col="dose_value",
    reference_key="zero_dose",
    embedding_key="X_pca",
)
fit_dose_response(doses, dose_col="dose_value")
figure = plot_dose_response(doses, dose_col="dose_value")
```

The returned AnnData retains mean expression in `X` and group distances in
`obs["distance"]`. Fits accept an observation column or feature name and write
the fitted response, EC50, standard error, slope, asymptotes, and R² to
`obs`. The range flag reports whether EC50 falls strictly within the observed
positive doses. Fits that fail produce NaNs and a warning.
