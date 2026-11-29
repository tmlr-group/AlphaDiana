# Pertpy statistical tests

Python APIs under `alphadiana.analysis` that reproduce pertpy analyses on
observed single-cell data: reference datasets and annotations, perturbation
spaces, group distances and permutation tests, differential expression,
gene-set analysis, Milo, composition models and published case studies.

Install AlphaDiana with the `bio-statistics` extra for the shared statistics
stack. Each section names any additional extra and Python version it needs.

| Task | Section | Extra |
| --- | --- | --- |
| Load public tutorial data | [Reference datasets](#reference-datasets) | `bio-reference-data` |
| Join published cell line measurements | [Cell line reference annotations](#cell-line-reference-annotations) | `bio-cell-line-annotations` |
| Annotate compounds from PubChem | [Compound annotations](#compound-annotations) | `bio-compound-annotations` |
| Check labels against CLO or Ensembl | [Cell Line Ontology and human Ensembl lookup](#cell-line-ontology-and-human-ensembl-lookup) | `bio-reference-ontologies` |
| Build and cluster perturbation spaces | [Perturbation spaces](#perturbation-spaces) | `bio-perturbation-space`, `bio-mlp-space` |
| Classify perturbation efficacy | [Mixscape and Mixscale](#mixscape-and-mixscale-on-observed-screens) | `bio-perturbation-efficacy` |
| Estimate treatment effects | [CINEMA-OT](#cinema-ot-treatment-effect-analysis) | `bio-cinemaot` |
| Compare group profiles | [Group profile distances](#group-profile-distances) | — (Wasserstein: `bio-optimal-transport`) |
| Test distances by permutation | [Energy-distance permutation test](#energy-distance-permutation-test) | — |
| Score saved predictions | [Evaluate saved expression predictions](#evaluate-saved-expression-predictions) | `bio-expression-predictions` |
| Differential expression | [OLS](#fixed-effect-differential-expression), [PyDESeq2](#pydeseq2-differential-expression), [edgeR](#edger-differential-expression), [paired tests](#paired-and-unpaired-differential-expression) | `bio-pseudobulk`, `bio-pydeseq2`, `bio-edger`, `bio-expression-tests` |
| Gene-set analysis | [Overrepresentation](#gene-set-overrepresentation), [ranked enrichment](#ranked-gene-set-enrichment) | `bio-gsea`, `bio-enrichment-data` |
| Neighborhood abundance | [Milo](#milo-neighborhood-abundance) | `bio-milo-pydeseq2`, `bio-milo-plots`, `bio-milo-groups` |
| Cell-type composition | [scCODA](#sccoda-cell-type-composition), [tascCODA](#tasccoda-lineage-aware-composition), [figures](#composition-figures) | `bio-sccoda`, `bio-tasccoda`, `bio-composition-plots` |
| Prioritize cell types | [Augur](#augur-cell-type-prioritization) | `bio-augur` |
| Multicellular programs | [DIALOGUE](#dialogue-multicellular-programs) | `bio-pseudobulk`, `bio-statistics` |
| Dose responses | [Observed dose responses](#observed-dose-responses) | `bio-dose-response` |
| Published case studies | [McFarland](#mcfarland-observed-drug-response-study), [Norman](#norman-observed-screen-study), [Zhang](#zhang-treatment-and-composition-study) | `bio-mcfarland-study`, `bio-norman-study`, `bio-zhang-study` |

`—` means the section needs no extra beyond `bio-statistics`.

## Reference datasets

Install `alphadiana[bio-reference-data]` with Python 3.13. Use
`available_pertpy_datasets()` to list the supported names.

```python
from alphadiana.analysis.pertpy_datasets import load_pertpy_dataset

adata = load_pertpy_dataset("distance_example")
multimodal = load_pertpy_dataset("papalexi_2021", path="papalexi_2021.h5mu")
```

- The registry records the original filenames and SHA-256 digests of the
  published inputs used with pertpy 1.5.1. Local (`path=`) and automatic
  downloads verify the same digest.
- AnnData is read directly, without subsetting or normalization.
- `papalexi_2021` returns MuData with the original modality order and pulls
  observation and variable annotations onto its global axes, as pertpy does.

Dataset-specific notes:

| Dataset | Note |
| --- | --- |
| Burczynski (bulk) | Read from the original GEO SOFT matrix with Scanpy's SOFT reader. Keep the `.soft.gz` suffix on local copies. Feature names can repeat. |
| `smillie_2019` | Pass the original `smillie_2019.h5ad.zip`. Diana checks the archive digest and reads its `smillie_2019.h5ad` member. |
| Tian iPSC | The pinned upstream URL returns 404 (it says `iPad`). Diana uses the published `tian_2019_iPSC.h5ad`, which matches the upstream cache name. |
| `dixit_2016_raw`, `frangieh_2021_raw` | The pinned mirror serves byte-identical contents for both; each keeps its upstream filename. The raw Dixit payload's provenance is therefore unconfirmed. |

## Cell line reference annotations

Install `alphadiana[bio-cell-line-annotations]` for the loaders and
correlation, plus the `analysis` extra for plotting. Functions live in
`alphadiana.analysis.cell_line_annotations`. Automatic downloads use the
frozen pertpy snapshots; pass `path` to read a local table in the same format.

| Function | Sources and output |
| --- | --- |
| `annotate_cell_lines` | DepMap or CancerRxGene columns in `obs` |
| `annotate_bulk_rna` | Sanger or Broad expression in `obsm` |
| `annotate_protein_expression` | Sanger intensity or z-score in `obsm` |
| `annotate_gdsc_response` | GDSC1 or GDSC2 fitted log IC50 and AUC in `obs` |
| `annotate_prism_response` | PRISM fitted IC50, EC50 and AUC in `obs` |

Lookup and join behaviour:

- Inspect available identifiers with `load_cell_line_reference` and
  `lookup_cell_line_reference`. The lookup returns one match flag per input
  ID, preserving order and duplicates.
- Joins keep unmatched rows as missing and keep the observation index. A join
  with no matching cell lines raises an error.
- CancerRxGene has two stripped aliases that identify several lines. When
  the model IDs are known, use `reference_id="Model ID"` with the matching
  query column.

Correlation:

- `correlate_cell_line_profiles` takes observed and reference profiles on the
  same ordered features. It returns separate Pearson coefficients and
  p-values for observations with and without reference rows.
- `plot_cell_line_correlation` shows paired values for selected matches.

## McFarland observed drug-response study

Install `alphadiana[bio-mcfarland-study]` on Python 3.13 or later, with R and
Bioconductor edgeR. Inputs are the published McFarland H5AD and the public
DepMap, CLUE, GDSC and Broad RNA tables. Each stage loads the default verified
source; pass the corresponding `*_path` argument to use a local copy.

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

| Stage | Behaviour |
| --- | --- |
| Preprocessing | Keeps `layers["raw_counts"]` for edgeR; computes UMAP on normalized expression. |
| Baseline | Aggregates observed controls by cell line and aligns ENSEMBL features with the Broad table. |
| edgeR | Fits each cell line with at least 20 measured cells across control and Dabrafenib. |
| OLS | Uses the intersecting GDSC cell lines in the edgeR table's order. Slope and intercept p-values get separate Benjamini–Hochberg adjustments. |
| Single-gene plot | Uses the `UBE2V2` label for the `UBE2V2` values analyzed in the original tutorial. |

## Compound annotations

Install `alphadiana[bio-compound-annotations]` for live PubChem lookups.

```python
from alphadiana.analysis.compound_annotations import annotate_compounds, lookup_compounds

reference = lookup_compounds(["aspirin", "caffeine"])
annotated = annotate_compounds(cells, query_id="compound_cid", by="cid", copy=True)
```

- The lookup keeps request order and duplicates and returns `pubchem_name`,
  `pubchem_ID` and `smiles`. A missing record yields missing values.
- Annotation preserves existing observation columns and raises when no
  identifier matches. `verbosity` controls how many unmatched identifiers are
  logged.
- PubChem updates its catalog: save the lookup table for a reproducible run.

## Cell Line Ontology and human Ensembl lookup

Install `alphadiana[bio-reference-ontologies]` in Python 3.12. The returned
Bionty objects inspect and search the public reference releases.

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

- Releases: CLO 2022-03-21 and human Ensembl release-110.
- Bionty connects to the public `bionty-assets` S3 bucket when opening either
  release, even when a local table already exists.
- The Python 3.12 extra pins the search dependencies that reproduce the saved
  `__agg__`, `__ratio__` and first five JURKAT matches. On other Python
  versions, search results follow the installed provider.

## Perturbation spaces

Install `alphadiana[bio-perturbation-space]` to use
`alphadiana.analysis.perturbation_spaces`.

| Function | Representation |
| --- | --- |
| `embedding_space` | External vectors aligned to the observed labels |
| `centroid_space` | Observed cells nearest the mean of each condition |
| `distance_space` | Pairwise distances in both `X` and `obsp["distances"]` |
| `logistic_regression_space` | One-vs-rest coefficients and held-out accuracy |

| Helper | Purpose |
| --- | --- |
| `cluster_space` | K-Means or HDBSCAN on a space. |
| `evaluate_space_clustering` | NMI and ARI from the fitted labels; silhouette width from the reference labels, following pertpy. |
| `plot_space_similarity` | Plots saved distances or computes them from the selected coordinates. |

`alphadiana.analysis.perturbation_comparison` compares fixed observed and
estimated profiles by normalized classification accuracy or nearest-neighbor
label proportions. It accepts dense and sparse matrices. Choose a neighbor
count that fits the indexed profiles; requests with missing neighbors raise
an error.

### MLP classifier space

Install `alphadiana[bio-mlp-space]` with Python 3.12 or later to train the
JAX and Flax classifier. Pass observed cells and the observation column that
holds their class labels.

```python
from alphadiana.analysis.mlp_classifier_space import mlp_classifier_space

profiles = mlp_classifier_space(cells, target_col="perturbation", seed=42)
```

- Input defaults to `.X`; set `layer_key` or `embedding_key` to fit a stored
  representation.
- Returns one row per observed label: the mean of the penultimate hidden
  activations within that label. Constant observation metadata follows its
  label.
- For small studies, reduce `batch_size` so every training epoch has at least
  one batch.

## Norman observed screen study

Install `alphadiana[bio-norman-study]` with Python 3.13 or later. Load the
published Norman H5AD and keep the original observation order through the
signature and class analysis. Full-data silhouettes may take several minutes.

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

- The classifier excludes NP observations and keeps the notebook's original
  architecture and five-epoch limit.
- Label transfer uses the fitted connectivity graph and stores the entropy in
  `profiles.obs["perturbation_transfer_uncertainty"]`. Transferred classes
  are imputed labels.
- When all known neighbors have zero weight, the example reproduces pertpy's
  first-label choice and leaves uncertainty missing. Call
  `transfer_norman_programmes(profiles)` to keep their `Unknown` labels
  instead.
- `nearest_perturbations` ranks distances between observed profiles.

## Mixscape and Mixscale on observed screens

Install `alphadiana[bio-perturbation-efficacy]` with Python 3.13 or later.
Use the recorded labels and replicate IDs from the observed experiment. The
nearest-control signature expects normalized, log-transformed expression.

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

| Output | Location |
| --- | --- |
| Perturbation signature | `layers["X_pert"]` |
| Mixscape classes and posteriors | `obs` |
| Mixscape projection and LDA inputs | `uns` |
| Mixscale continuous scores | `obs["mixscale_score"]` |
| Mixscale per-target projections and marker lists | `uns` |

- The numerical methods update the supplied AnnData by default; pass
  `copy=True` to return a separate object.
- Mixscape plots: class proportions, score density, heatmap, violin and LDA.
- Projection keys are strings so they can be saved in H5AD. Escaping: `/` →
  `%2F`, `%` → `%25`, null → `%00`, empty key → `%`, and the dot-only keys
  `.` and `..` → `%2E` per dot. Mixscape records whether it escaped keys, so
  the density plot also reads raw keys written by pertpy.
- Mixscale keeps original feature names in its projection tables; the AnnData
  writer requires HDF5-compatible names for those table columns.

## CINEMA-OT treatment effect analysis

Install `alphadiana[bio-cinemaot]` with Python 3.13 or later. Use an
observed AnnData with a control label and a fitted cell embedding.

```python
from alphadiana.analysis.cinemaot import Cinemaot

model = Cinemaot()
effects = model.causaleffect(cells, pert_key="condition", control="control", return_matching=True)
```

- `causaleffect` writes the confounder representation to `cells.obsm["cf"]`.
  The returned AnnData keeps treated cells in their original order, with
  treatment effects in `.X`, their embedding in `obsm["X_embedding"]` and the
  optional transport matrix in `obsm["ot"]`.
- `causaleffect_weighted` matches observed cells after stratified
  resampling. Unpack it as `resampled_cells, effects` and use the resampled
  cells for later aggregation and plots.
- `generate_pseudobulk` summarizes the fitted response and confounder groups.
- `plot_vis_matching` shows how the control cell groups contribute to the
  response groups.

## Group profile distances

```python
from alphadiana.analysis.group_distances import GroupDistance

distance = GroupDistance("pearson_distance", layer_key="log_expression")
pairwise = distance.pairwise(cells, groupby="condition")
means, variances = distance.onesided_distances(
    cells, groupby="condition", selected_group="control", bootstrap=True, random_state=42,
)
```

Profile metrics: `euclidean`, `root_mean_squared_error`, `mse`,
`mean_absolute_error`, `pearson_distance`, `spearman_distance`,
`kendalltau_distance`, `cosine_distance`, `r2_distance` and `mahalanobis`.
Upstream treats `root_mean_squared_error` as an alias for the Euclidean norm.

- `agg_fct` replaces the default column mean.
- A distance object also accepts two cell matrices directly or through its
  `bootstrap` method.
- Groups keep first-observation order by default; pass `groups` to set the
  order explicitly.
- Pairwise tables compute the upper triangle and mirror it.
- One-sided results pass each requested group as the first argument and the
  selected group as the second. Direction matters for R² and Mahalanobis.
- Bootstrap resamples each group independently, with replacement, at its
  original size and returns a population variance.

### Cell-pair metrics

`GroupDistance("edistance")` and `GroupDistance("mean_pairwise")` accept two
cell matrices or an AnnData object with group labels.

- Energy distance reuses within-group Euclidean means for ordinary pairwise
  and one-sided calls. `mean_pairwise` uses the mean of all cross-group cell
  distances.
- A cached cell-to-cell matrix in `adata.obsp` is used by group bootstrap for
  either metric and by `mean_pairwise` without bootstrap. These paths create
  the matrix when absent; `precompute_distances(adata, n_jobs=1)` creates it
  explicitly.
- The cache needs memory proportional to the square of the cell count.
  `distance.precomputed_key` locates it. The key includes the matrix
  namespace, name and metric, so different inputs never share an entry.
  Recompute the cache if you replace the input matrix.
- `cell_wise_metric` sets the cached cell-to-cell metric. Direct matrix calls
  default to Euclidean distance; for a direct `mean_pairwise` call or
  bootstrap, pass `metric` and its options.
- Group bootstrap returns zero on the pairwise diagonal and for the selected
  group in one-sided comparisons. Direct `bootstrap(left, right)` resamples
  both matrices, even when they refer to the same group.

### Distribution and classifier distances

`GroupDistance` also supports `mmd`, `sym_kldiv`, `t_test`, `ks_test`,
`nb_ll`, `mean_var_distribution`, `classifier_proba` and `classifier_cp`.

| Metric | Behaviour |
| --- | --- |
| `t_test` | Mean of absolute feature-wise Welch statistics. |
| `nb_ll` | Fits the left group and evaluates the right group on raw non-negative integer counts. |
| `mmd` | `kernel="linear"`, `"rbf"` or `"poly"`; optional `gamma` and `degree` control the nonlinear kernels. Reuses within-group kernel means for ordinary pairwise and one-sided calls. |
| `classifier_proba` | Follows pertpy's unseeded 20% holdout from the right group. |
| `classifier_cp` | One-sided comparisons only, without bootstrap. Trains on `adata.X` from all groups except the reference, even when the result includes only a subset of them. |
| `ks_test` | Treats infinities as CDF endpoints and propagates NaN in scalar comparisons, following the pinned implementation. |

### Wasserstein distance

Install `alphadiana[bio-optimal-transport]` and select
`GroupDistance("wasserstein")` for scalar, pairwise, one-sided and bootstrap
calculations.

- Cost: the regularized OTT-JAX Sinkhorn cost. The epsilon scale is the
  population standard deviation of the unpadded squared Euclidean cost;
  padded observations have zero mass.
- A non-finite transport cost returns `1.0`, following the pinned reference.

## Energy-distance permutation test

Input: an AnnData object with cell coordinates in `obsm["X_pca"]` and labels
in `obs["perturbation"]`. Pass `obsm_key` or `layer_key` to select another
matrix and `groupby` for another label column. The non-bootstrap
`pairwise_energy_distance` API accepts the same matrix selection.

```python
from alphadiana.analysis.energy_distance_permutation import permutation_test_energy_distance

tests = permutation_test_energy_distance(cells, contrast="control", random_state=142)
```

- Each observed group is tested against the contrast. Defaults: 1,000
  shuffles (`n_perms`) and Holm–Šidák correction (`correction`) at 0.05.
- The result keeps first-occurrence order and categorical metadata of the
  observed groups, and reports the distance, raw and adjusted p-values, and
  both significance flags.
- The contrast takes part in the correction family and is then reported with
  distance zero and p-values of one, following pertpy.

| `method` | Behaviour |
| --- | --- |
| `"precomputed"` (default) | Keeps one pairwise distance matrix per tested group. |
| `"direct"` | Recomputes means from cell coordinates for each draw. |

Each path is repeatable with a seed, but the two visit groups in different
orders and can produce different draws from the same seed. When a run
includes tied distances, keep the Numba version and thread count fixed to
repeat it. Both paths follow the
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

- By default `edistance` and `mean_pairwise` use precomputed cell distances;
  other scalar metrics use direct cell comparisons. For cached tests, set
  `cell_wise_metric` on the distance object.
- Tests keep first-observed group order. The reference row's floor p-value is
  included in the correction family; the row is then reported as distance 0
  and p-values 1.
- A seed controls the label permutations. The classifier holdout has its own
  unseeded draws.

To score observed against predicted matrices, call
`GroupDistance.compare_distance(perturbed, predicted, control)`. The score is
the distance to the observed perturbation divided by the distance to control.
With `mode="scaled"`, the scaler is fitted to control or to the combined
observed groups and then transforms the observed perturbation and prediction.

## Evaluate saved expression predictions

Install `alphadiana[bio-expression-predictions]` with Python 3.12 or later.
Put saved predictions, observed perturbations and controls in one AnnData on
the same expression scale and gene order. Record the cell type and condition
for every row.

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

- The score table holds scaled energy distance and the mean–variance
  distribution distance for each cell type and prediction condition.
- The regression compares per-gene means by default; `statistic="variance"`
  compares per-gene variances. Pass a third condition as `comparison` to
  overlay its variance on the same plot.
- The regression returns squared correlations for all genes and, if
  supplied, for the selected feature list.

Reproducing the scGen tutorial:

- Use the original held-out CD4 prediction matrix with the observed Kang
  conditions. The tutorial commit does not include that matrix or the
  checkpoint.
- The original notebook passes its full differential ranking for the second
  score and highlights only the first ten genes.
- The notebook's `compare_dist` and `mean_var_distn` correspond, in pertpy
  1.5.1, to `Distance("edistance").compare_distance(..., mode="scaled")` and
  `Distance("mean_var_distribution")`. The score comparison uses those 1.5.1
  methods with the notebook's original seeded input.

## Fixed-effect differential expression

Input: an AnnData object with one observation per sample. Choose the
expression scale before fitting. `layer` selects a dense or sparse expression
layer and `mask` selects a Boolean column in `var`.

To aggregate cells by sample first, install the `bio-pseudobulk` extra
(Python 3.13 or later) and call `aggregate_pseudobulk`. It uses the Scanpy
1.13 aggregation backend from the pinned pertpy release.

```python
from alphadiana.analysis.pseudobulk import aggregate_pseudobulk

by_sample = aggregate_pseudobulk(
    cells, target_col="sample", groups_col="cell_type", layer_key="counts",
)
```

The result has one observation per observed sample and cell-type
combination. It stores the aggregation in both `.X` and its named layer and
keeps metadata that is constant within every group. Subset the rows to suit
your sample-level design before fitting.

```python
from alphadiana.analysis.expression_ols import fit_ols_expression

fit = fit_ols_expression(samples, design="~ condition + batch", layer="log_expression")
case = fit.contrast(column="condition", baseline="control", group_to_compare="case")
genes = fit.test_contrasts({"case vs control": case})
```

- `fit.design` exposes the fitted design. You can instead pass a numeric
  design with samples in AnnData order and a positional contrast vector. A
  labeled design or contrast must have axes in the fitted order.
- Result columns per gene: coefficient contrast (`log_fc`), standard error
  (`sd`), t statistic, raw p-value and Benjamini–Hochberg adjusted p-value.
  Adjustment and p-value sorting apply within each contrast.
- OLS uses the supplied expression scale, so `log_fc` is in log units when
  the input is logged.

This API implements the fixed-effect OLS path of
[pertpy Statsmodels](https://github.com/scverse/pertpy/blob/9829c1a284c7bd2e9e5706fd4a743f46f45fb875/src/pertpy/tools/_differential_gene_expression/_statsmodels.py).

### GLM and random-intercept expression models

`fit_statsmodels_expression` fits one model per selected feature with a
Statsmodels class and its constructor options, for example
`regression_model=sm.GLM` with
`family=sm.families.NegativeBinomial(alpha=1)`. Set `n_jobs` to parallelize.

- Linear mixed model: use a single random intercept in the formula, such as
  `~condition + (1 | donor)`. The fit uses REML and tests fixed-effect
  contrasts with Satterthwaite degrees of freedom.
- Contrast results use the OLS schema; degenerate feature fits keep their
  rows with undefined results.
- GLM and mixed-model fits expose per-feature `models` for diagnostics.
  Mixed-model diagnostics fit individual Statsmodels MixedLM objects on
  access, while the result table uses the Satterthwaite tests.
- A fixed-effect design with no extra model options reuses the OLS entry
  point.

## PyDESeq2 differential expression

Install `alphadiana[bio-pydeseq2]` on Python 3.12 or later. Use a separate
environment from `bio-clustering`: PyDESeq2 0.6 requires pandas 2.3 or later
and that extra pins pandas 2.2.3.

```python
from alphadiana.analysis.expression_pydeseq2 import fit_pydeseq2_expression

fit = fit_pydeseq2_expression(counts, design="~ batch + condition", n_cpus=1)
treated = fit.contrast(column="condition", baseline="control", group_to_compare="treated")
table = fit.test_contrasts({"treated": treated})
figure = fit.plot_disp_ests(return_fig=True)
```

- Input: sample-level counts. `layer` selects raw counts and `mask` a Boolean
  column in `adata.var`. Pass a formula or a sample-aligned design matrix.
- The fit keeps the PyDESeq2 dataset and reuses it for each Wald contrast.
  Formula designs also expose `fit.cond` for building arbitrary condition
  vectors.
- Output: rows ordered by p-value within each contrast, with `variable`,
  `log_fc`, `p_value`, `adj_p_value`, `contrast`, plus `baseMean`, `lfcSE`
  and `stat`.
- PyDESeq2 controls Cook's filtering and independent filtering. Pass
  `lfc_shrink` with a coefficient name for apeGLM shrinkage.

## EdgeR differential expression

Install `alphadiana[bio-edger]` with a working R installation and add `edgeR`
through Bioconductor.

```python
from alphadiana.analysis.expression_edger import fit_edger_expression

fit = fit_edger_expression(counts, design="~ batch + condition", layer="counts")
treated = fit.contrast(column="condition", baseline="control", group_to_compare="treated")
table = fit.test_contrasts({"treated": treated})
```

- Input: sample count data with a formula or sample-aligned matrix. A Boolean
  `mask` column in `adata.var` selects features before fitting.
- Fitting runs `DGEList`, `calcNormFactors`, `estimateDisp` and `glmQLFit`;
  extra arguments are passed to `glmQLFit`.
- Each contrast uses `glmQLFTest` and returns the complete `topTags` table,
  ordered by p-value with Benjamini–Hochberg correction. Columns: `variable`,
  `log_fc`, `logCPM`, `F`, `p_value`, `adj_p_value` and `contrast`.
- Floats within `1e-6` of an integer keep their original values, as in
  pertpy.

## Paired and unpaired differential expression

Install the `bio-expression-tests` extra and call `compare_expression_groups`
on sample-level profiles.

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

| `method` | Paired (`paired_by` set) | Unpaired (`paired_by` omitted) |
| --- | --- | --- |
| `"t_test"` | Paired t-test | Unpaired t-test |
| `"wilcoxon"` | Signed-rank test | Mann–Whitney U |
| `"permutation"` | Permutation test over paired samples | Permutation test over independent groups |

- Paired tests need one observation from each condition per sample ID. Diana
  raises an error if any pair ID is missing (the pinned pertpy can silently
  drop those observations) or if a requested group has no observations.
- Permutations: set `n_permutations` and pass `test_kwargs={"rng": 42}` for
  results that are reproducible across `n_jobs`. The permutation statistic
  uses a pseudocount by default.
- `mask` selects a Boolean column in `samples.var` to restrict the tested
  variables.
- The statistic receives the baseline first. `log_fc` is log2 of the
  comparison mean minus log2 of the baseline mean.
- Benjamini–Hochberg correction covers the non-NaN p-values across all
  comparisons in the call.
- As in the pinned pertpy revision, the optimized default unpaired
  Mann–Whitney test returns NaN for all-equal columns when both groups have
  more than eight observations.

## Gene-set overrepresentation

Input: an AnnData object with Scanpy `rank_genes_groups` results and a named
gene-set collection.

```python
from alphadiana.analysis.gene_set_enrichment import gene_set_overrepresentation

tables = gene_set_overrepresentation(
    cells,
    gene_sets={"example_set": ["CD3D", "CD3E"]},
    direction="up",
    corr_method="benjamini-hochberg",
)
```

- Tests enrichment among significant markers in each cluster and returns a
  separate corrected table per cluster.
- Gene sets are intersected with the measured gene universe. If no set
  overlaps it, each cluster gets an empty table.
- To select categories from a nested collection, pass `nested=True` and
  `categories`.
- Compute marker ranks on the same feature universe as `adata.var_names`. If
  `adata.raw` contains additional genes, set `use_raw=False` when ranking.
  Diana rejects ranks known to use a different raw universe or with
  significant markers outside the measured universe.

## Ranked gene-set enrichment

Install `alphadiana[bio-gsea]` and supply a named gene-set collection.
Compute marker scores with Scanpy `rank_genes_groups` first.

```python
from alphadiana.analysis.gene_set_enrichment import (
    gene_set_enrichment,
    plot_gene_set_enrichment,
)

tables = gene_set_enrichment(cells, gene_sets=gene_sets)
figures = plot_gene_set_enrichment(cells, tables, n=5)
```

- blitzGSEA runs on the saved marker scores in each cluster; `absolute=True`
  ranks their magnitudes.
- Each table holds the enrichment score, normalized score, p-value, Sidak and
  BH adjustments, matched set size and leading-edge genes.
- `nested=True` with `categories` selects sets by category. A set in several
  selected categories takes its gene list from the first one.
- The selected sets and plotting signatures are saved in
  `cells.uns["pertpy_enrichment_gsea"]`. Use `key_added` and the matching
  `key` to keep more than one analysis.
- The plotting function returns Matplotlib figures keyed by cluster and draws
  up to the available number of results. Pass `show=True` to display them.

### Default ChEMBL gene sets

When `gene_sets` is omitted, both functions use the scverse ChEMBL catalog.

- Install `alphadiana[bio-enrichment-data]` (included in `bio-gsea`) for the
  automatic download. The cache verifies the pinned SHA-256 before reading.
- `categories` selects one or more ChEMBL catalog groups.
- Offline: load a copy with `load_chembl_gene_sets(path)` and pass it as
  `gene_sets` with `nested=True`.

### Per-cell gene-set scores

`score_gene_sets` scores cells from log-normalized expression in `X` or a
layer. Install `alphadiana[bio-enrichment-data,bio-milo-plots]` for the
default catalog and the Scanpy dotplot.

```python
from alphadiana.analysis.gene_set_scores import plot_gene_set_scores, score_gene_sets

scores = score_gene_sets(cells, categories=["B01", "L01"], method="seurat")
plot = plot_gene_set_scores(cells, groupby="cell_type", categories=["B01", "L01"])
```

- Scores are a measured-gene mean, or, with `method="seurat"`, the mean minus
  a seeded background profile.
- Gene sets: the default ChEMBL catalog, or flat or nested sets you supply. A
  nested mapping of categories to gene sets groups the saved score columns
  for plotting.
- Scores are saved on the cell axis in `obsm`, so they follow cell selection
  and H5AD round trips. Matched and full gene lists are saved in `uns` under
  the same key.

#### DGIdb and PharmGKB

| Function | Purpose |
| --- | --- |
| `load_drug_interactions` | Reads the source interaction table. |
| `load_interaction_gene_sets` | Groups the rows into named gene sets for `score_gene_sets(..., nested=True)`. |

- Both accept a local source file. Automatic downloads verify the same frozen
  public assets used to check parity with pertpy 1.5.1.
- Missing gene names stay in the input table and are omitted from the
  derived gene lists.
- PharmGKB keeps gene-to-chemical and gene-to-disease associations and
  excludes rows marked `not associated`.

To group existing score columns by label, pass `source="dgidb"` or
`source="pharmgkb"` to `plot_gene_set_scores`:

- Default label column: `interaction_type` for DGIdb, `Type` (`Chemical` or
  `Disease`) for PharmGKB. Set `category_name` for another source column.
- Category labels are text, including numeric categories. Missing values
  appear under `Unknown/Other`. A label shared by several categories shows
  the same saved score in each.

PharmGKB data is attributed to
[PharmGKB](https://www.pharmgkb.org/page/citingPharmgkb) under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

#### Annotation and reference signatures

- `annotate_drug_genes` adds reported compound labels to `var["compounds"]`
  for ChEMBL, DGIdb or PharmGKB; PharmGKB also adds `var["diseases"]`.
  `lookup_drug_annotations` checks gene or label membership. Both keep the
  supplied identifier order and accept local sources.
- `annotate_mechanism_of_action` matches CLUE perturbagen names
  case-insensitively. It can check a target column and mask annotations for
  unconfirmed targets. Confirmation follows pertpy's substring comparison
  against the reported target field; missing targets are unconfirmed.
  Existing observation columns and their order are preserved.
- Human Cytokine Dictionary: install `alphadiana[bio-cytokine-annotations]`.
  Pass the table from `load_cytokine_dictionary` to `cytokine_gene_sets` to
  select a cell type, direction, effect size, adjusted p-value and the
  treatment of well-biased genes. The resulting gene sets work with the
  enrichment and per-cell scoring functions above.

### Compare saved signed signatures

`signature_reversal` compares measured effects relative to matched controls
with a signed query.

- Input: one observed comparison per AnnData row, with per-gene effects in
  `X` or a named layer. Supply a signed query or separate up and down gene
  names.
- The weighted connectivity uses only the sign of the query effects. It
  groups ties, counting hits and misses within each rank before summing. The
  positive excursion wins equal magnitudes, so reordering tied genes cannot
  flip the sign.
- Stored outputs: connectivity, its negated score, rank and matched genes for
  auditing.

## Milo neighborhood abundance

First compute a Scanpy neighbor graph with `scanpy.pp.neighbors`; set
`neighbors_key` if you stored it under a named key. Milo samples and refines
neighborhood centers in the stored embedding selected by that graph.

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

| Object | Content |
| --- | --- |
| `cells.obsm["nhoods"]` | Membership matrix: cells × neighborhoods. |
| `neighborhoods.X` | Sparse counts with biological replicates as rows. |
| `neighborhoods.var` | Each center and its distance to the farthest recorded neighbor; test results after fitting. |

Use sample IDs that distinguish biological replicates. Each sample must have
one value for each model covariate.

| Solver / design | Requirement | Test |
| --- | --- | --- |
| Default | `alphadiana[bio-milo-pydeseq2]` | PyDESeq2 dispersion estimation, Milo's TMM normalization and likelihood ratio test. |
| `solver="edger"` | `alphadiana[bio-edger]` with R, edgeR, limma and statmod | Robust legacy quasi-likelihood F-test. |
| Term such as `(1 \| donor)` | `bio-statistics` | Negative binomial mixed model. |

- Pass `model_contrasts` for an explicit contrast such as
  `conditionTreatment-conditionControl`.
- The returned table and `neighborhoods.var` keep the original neighborhood
  order. `SpatialFDR` weights by inverse center distance.
- A neighborhood with no cells in the fitted samples keeps its row, with
  missing test statistics and `SpatialFDR` set to 1.

### Milo figure data

Install `alphadiana[bio-milo-plots]` (Scanpy 1.13, Python 3.13 or newer) in a
separate environment from `bio-clustering`. Compute UMAP on the cell-level
graph, then store the neighborhood overlap graph.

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

| Function | Purpose |
| --- | --- |
| `annotate_milo_neighborhoods` | Categorical annotation: cell-type proportions and the most common type per neighborhood. |
| `annotate_milo_neighborhoods_continuous` | Numeric annotation: neighborhood means. |
| `plot_milo_annotation_graph` | Colors the graph by a category. |
| `plot_milo_abundance_by_annotation` | Compares fold changes between annotations; pass `cells=cells` to reuse the stored Scanpy palette. |
| `plot_milo_counts` / `milo_count_plot_data` | Counts by sample condition; the data has `sample_id`, `condition`, `n_cells` and `log_n_cells`. |
| `plot_milo_neighborhood(cells, 0)` | Membership in one neighborhood on the cell embedding. The index selects a column of `cells.obsm["nhoods"]`; labels are local to the figure. Pass `save` a file path to export. |

### Milo neighborhood groups and markers

Install `alphadiana[bio-milo-groups]` for Louvain clustering and Scanpy
aggregation, plus `bio-milo-pydeseq2` for the default expression solver or
`bio-edger` with R and edgeR for the edgeR solver.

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

- Grouping uses the stored overlap graph. By default Louvain cannot join two
  significantly enriched neighborhoods with opposite fold-change signs
  through their direct edge. `max_lfc_delta` filters edges by fold-change
  difference; `subset_nhoods` clusters selected neighborhoods.
- Cell annotation uses the most frequent group among labeled memberships.
- The marker test sums raw counts per sample and group, then contrasts each
  group with the rest. Supply `baseline` and `group_to_compare` for one
  contrast.
- `add_milo_sample_covariates` copies constant metadata to the sample axis.
- `add_milo_neighborhood_expression` saves the neighborhood mean of each
  feature in `varm["expr"]` or `varm["expr_<layer>"]`, with columns in
  `cells.var_names` order.

### Test gene expression within neighborhoods

Install `alphadiana[bio-pseudobulk,bio-statistics]`, plus `bio-pydeseq2` for
the default test. Use the same cell and neighborhood AnnData objects as for
the abundance test, and build the Milo graph before plotting.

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

- Each tested neighborhood supplies one pseudobulk per retained sample.
- The default solver runs the PyDESeq2 Wald test. `solver="statsmodels"`
  defaults to a negative-binomial GLM with a log-library-size offset.
- Rows include per-neighborhood BH and per-gene spatial FDR. Skipped
  neighborhoods and filtered genes keep rows with missing statistics.

## scCODA cell-type composition

Install `alphadiana[bio-sccoda]` on Python 3.12 or newer. Aggregate observed
cell labels by biological sample, or supply an existing sample-by-cell-type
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

- Preparation applies the pertpy reference rule, removes the first Patsy
  design column and replaces zero counts with 0.5.
- The fitter uses NumPyro NUTS by default; `algorithm="HMC"` selects
  Hamiltonian Monte Carlo.
- Preparation and fitting return a copy. The fitted object stores sampler
  state and diagnostics in `uns["scCODA_params"]` and cell-type tables in
  `varm`.
- `update_sccoda_effects` changes the saved expected FDR and effect tables
  using the existing draws.
- `sccoda_arviz` reconstructs labeled posterior draws and can compute prior
  and posterior predictive groups.

## Zhang treatment and composition study

Install `alphadiana[bio-zhang-study]` with Python 3.13 or later. The case
study reproduces the published Zhang notebook: tumor response cohorts,
log-normalized PCA, UMAP, treatment group distances and scCODA comparisons.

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

- The boxplot uses an automatic reference cell type.
- For each of the two treatments, every observed `Group` value serves as the
  reference for a separate fit. Treatment contrasts fix `t_mono-FCN1` as the
  reference cell type.
- Each fit uses 1,000 warmup steps and 10,000 NUTS samples with seed 0, then
  extracts effects at FDR 0.1.
- To compare effect figures across processes, set the same `PYTHONHASHSEED`
  before startup: the pinned faceted plot iterates a set before sorting and
  can change cell-type order when some covariates have no effects.

## tascCODA lineage-aware composition

Install `alphadiana[bio-tasccoda]` for the NumPyro composition sampler with
an ETE tree. Supply a sample-by-cell-type AnnData and a lineage whose leaves
cover all cell-type names.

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

Model behaviour:

- Keeps the count matrix's cell-type order.
- The ancestor matrix excludes the root and collapses nodes with one child.
- The reference leaf and its ancestors have zero effect.
- Each node's spike-and-slab threshold determines credibility.
  `update_tasccoda_effects` changes the saved credible intervals without
  resampling.

Tree inputs and outputs:

- Pass `tree` as named Newick or an ETE tree, or build one with
  `tasccoda_tree_from_lineage` (cell observations) or
  `tasccoda_tree_from_dendrogram` (a saved Scanpy dendrogram).
- A legacy ToyTree also works: install `toytree>=3,<4` and pass it as `tree`
  to `prepare_tasccoda`. The fitter uses the named branches and the same axis
  order as Newick and ETE inputs.
- `tasccoda_arviz` reconstructs the labeled posterior and diagnostics.
- The fitted AnnData stores the collapsed tree as Newick and can be saved to
  H5AD.

## Augur cell-type prioritization

Install `alphadiana[bio-augur]` with Python 3.13 or later. Prepare an
observed expression matrix with a cell type and a condition column.

```python
from alphadiana.analysis.augur import Augur

augur = Augur("random_forest_classifier")
loaded = augur.load(cells, cell_type_col="cell_type", label_col="condition")
adata, results = augur.predict(loaded, random_state=41)
figure = augur.plot_lollipop(results, return_fig=True)
```

- `predict` writes the per-cell score to `obs["augur_score"]` and returns the
  summary metrics, fold scores and feature importances.
- `select_variance_features=False` selects the highly variable gene route.
- Beyond the pinned pertpy input handling, `load` encodes text labels for
  classification and `layer` fits the model on a named AnnData layer. Use a
  numeric label for regression.
- The returned AnnData holds nested per-resample records. Before writing
  H5AD, remove `adata.uns["augurpy_results"]` and save the result tables
  separately.
- Differential prioritization: run each of the two condition contrasts and
  its `augur_mode="permute"` background, then pass the four results to
  `predict_differential_prioritization` for the difference, empirical p-value
  and adjusted p-value by cell type.

## Composition figures

Install `alphadiana[bio-composition-plots]` to render sample proportions,
cell-type boxplots, prevalence and dispersion, and saved composition effects.
Count figures take the sample-level AnnData before model preparation; effect
figures take the fitted scCODA or tascCODA AnnData.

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

- `composition_boxplot_data`, `composition_dispersion_data` and
  `composition_effect_plot_data` return the tables behind the figures.
- Count boxplots support proportion, raw counts, natural log and base-ten
  log. The log scales substitute 0.5 for zero counts.

### Lineage trees and composition UMAPs

Install `alphadiana[bio-tasccoda-tree-plots]` to render fitted trees with ETE
and Qt. On a headless host set `QT_QPA_PLATFORM=offscreen`.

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

- `plot_tasccoda_tree` draws the saved lineage, or a separate named Newick or
  ETE tree. A tree override can change the plotted leaf order and branch
  distances; an unobserved leaf keeps its position and has no fitted
  cell-type effect.
- `tasccoda_tree_effect_data` returns the saved node and leaf effects in
  postorder.
- The effect UMAP needs `alphadiana[bio-milo-plots]` and the original cell
  AnnData with a stored UMAP. `composition_effect_umap_data` returns the
  mapped cell effects without modifying the cell or fitted objects.

## DIALOGUE multicellular programs

Install `alphadiana[bio-pseudobulk,bio-statistics]`. Provide processed cell
expression in `X`, PCA scores in `obsm["X_pca"]`, and observed sample,
cell-type and quality columns.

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

Use one configuration through all three stages:

| Stage | Stored results |
| --- | --- |
| `fit_programs` | PCA weights, initial gene signatures, permutation and correlation tables, cell-level CCA scores. |
| `test_celltype_pairs` | Pairwise REML tests. |
| `refine_scores` | Per-gene coefficients, refined signatures and `obsm["X_dialogue"]`. |

- The stages update the input AnnData and can resume from an H5AD with the
  same observations and settings. The constructor accepts the saved
  `uns["dialogue"]["params"]` as keyword arguments.
- Saved map keys percent-encode slashes (`%2F`) and percent signs (`%25`);
  cell-type pair keys join the two names with `_` and escape literal
  underscores as `%5F`. Lookup methods accept the original cell-type names.
- `get_program_genes` returns stored signatures. `find_extreme_score_genes`
  returns Scanpy ranks comparing cells with high and low program scores.
- Split violins and sample pair plots need `alphadiana[bio-distance]`.

## Observed dose responses

Install `alphadiana[bio-dose-response]` with Python 3.13 or later. Select an
AnnData of observed dose groups and label the measured controls before
computing distances.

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

- The returned AnnData keeps mean expression in `X` and group distances in
  `obs["distance"]`.
- Fits accept an observation column or feature name and write the fitted
  response, EC50, standard error, slope, asymptotes and R² to `obs`.
- The range flag reports whether EC50 lies strictly within the observed
  positive doses.
- Failed fits produce NaNs and a warning.
