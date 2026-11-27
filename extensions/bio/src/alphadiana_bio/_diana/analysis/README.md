# Bio analysis

Choose a saved-evidence or dataset analysis from the [Bio analysis guides](../../../../docs/analysis/README.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`third_party/`](third_party/README.md) | License texts document the separately attributed Pertpy and TransferLearning MMD code used by analysis. |
| [`_augur_models.py`](_augur_models.py) | Estimator primitives for Augur's repeated subsample validation. |
| [`_augur_plots.py`](_augur_plots.py) | Plots for fitted Augur scores and feature importances. |
| [`_cell_grouping.py`](_cell_grouping.py) | Inputs shared by analyses over labeled groups of AnnData observations. |
| [`_cell_pair_metric.py`](_cell_pair_metric.py) | Cell-pair Euclidean reductions with pertpy's input precision. |
| [`_cinemaot_math.py`](_cinemaot_math.py) | Rank dependence and matrix balancing used in CINEMA-OT. |
| [`_coda_engine.py`](_coda_engine.py) | NumPyro samplers and persisted posterior diagnostics for scCODA. |
| [`_dialogue_statistics.py`](_dialogue_statistics.py) | Numerical kernels for DIALOGUE program discovery and refinement. |
| [`_distribution_distances.py`](_distribution_distances.py) | Distances over feature-wise distributions of observed groups. |
| [`_efficacy_signatures.py`](_efficacy_signatures.py) | Perturbation signatures and expression markers from observed cells. |
| [`_expression_design.py`](_expression_design.py) | Shared sample design and contrast validation for expression backends. |
| [`_milo_glmm.py`](_milo_glmm.py) | Negative binomial mixed models for Milo neighborhood counts. |
| [`_milo_statistics.py`](_milo_statistics.py) | Normalization and likelihood calculations for Milo neighborhood counts. |
| [`_mixscape_mixture.py`](_mixscape_mixture.py) | Constrained spherical Gaussian mixtures for Mixscape classification. |
| [`_random_intercept.py`](_random_intercept.py) | REML and Satterthwaite kernels for one random intercept. |
| [`_tasccoda_model.py`](_tasccoda_model.py) | NumPyro model and initialization for tascCODA. |
| [`_wasserstein_distance.py`](_wasserstein_distance.py) | OTT-JAX regularized transport cost between observed cell groups. |
| [`augur.py`](augur.py) | Rank observed cell populations by cross-validated condition separability. |
| [`biollm_batch.py`](biollm_batch.py) | Batch and integration metrics for saved BioLLM embeddings. |
| [`cell_embedding.py`](cell_embedding.py) | Clustering measurements for a saved single-cell embedding. |
| [`cell_line_annotations.py`](cell_line_annotations.py) | Attach published cell line measurements to observed samples. |
| [`cell_type_composition.py`](cell_type_composition.py) | Cell-type counts and model inputs for compositional abundance analysis. |
| [`cinemaot.py`](cinemaot.py) | Analyze observed treatment and control cells with CINEMA-OT. |
| [`composition_visualization.py`](composition_visualization.py) | Observed composition and posterior effect figure sources for scCODA and tascCODA. |
| [`compound_annotations.py`](compound_annotations.py) | Look up public identifiers for observed compounds. |
| [`cytokine_signatures.py`](cytokine_signatures.py) | Load and filter observed Human Cytokine Dictionary signatures. |
| [`dialogue.py`](dialogue.py) | Discover coordinated cell-type programmes with DIALOGUE on observed expression. |
| [`dose_response.py`](dose_response.py) | Measure and fit dose responses from observed cell profiles. |
| [`drug_annotations.py`](drug_annotations.py) | Annotate observed genes and conditions using published drug metadata. |
| [`drug_interactions.py`](drug_interactions.py) | Load the public DGIdb and PharmGKB tables used by pertpy. |
| [`energy_distance.py`](energy_distance.py) | Pairwise energy distance on an existing cell representation. |
| [`energy_distance_permutation.py`](energy_distance_permutation.py) | Contrast-based permutation tests for Euclidean energy distance. |
| [`expression_edger.py`](expression_edger.py) | edgeR quasi-likelihood fits and differential-expression contrasts. |
| [`expression_ols.py`](expression_ols.py) | Fixed-effect differential expression on sample-level expression. |
| [`expression_predictions.py`](expression_predictions.py) | Evaluate saved expression predictions by cell type and against observed profiles. |
| [`expression_pydeseq2.py`](expression_pydeseq2.py) | PyDESeq2 fits and Wald contrasts on sample-level count data. |
| [`expression_statsmodels.py`](expression_statsmodels.py) | Statsmodels regression and random-intercept differential expression. |
| [`expression_tests.py`](expression_tests.py) | Paired and unpaired differential expression on sample-level profiles. |
| [`gene_set_enrichment.py`](gene_set_enrichment.py) | Gene-set enrichment testing on observed single-cell marker ranks. |
| [`gene_set_scores.py`](gene_set_scores.py) | Score measured gene sets per cell and plot grouped score summaries. |
| [`group_distance_permutation.py`](group_distance_permutation.py) | Monte Carlo permutation testing for observed group distances. |
| [`group_distances.py`](group_distances.py) | Compare profiles and cell distances between observed groups. |
| [`mcfarland_study.py`](mcfarland_study.py) | Analyze the observed McFarland drug-response and cell-line study. |
| [`milo_abundance.py`](milo_abundance.py) | Milo neighborhood construction and differential abundance on observed cells. |
| [`milo_expression.py`](milo_expression.py) | Sample-level expression tests within Milo neighborhoods. |
| [`milo_groups.py`](milo_groups.py) | Milo neighborhood means, groups, and pseudobulk group markers. |
| [`milo_visualization.py`](milo_visualization.py) | Prepare Milo neighborhood annotations, overlap graphs, and figures. |
| [`mixscale.py`](mixscale.py) | Mixscale scores for observed cell profiles. |
| [`mixscape.py`](mixscape.py) | Mixscape classification and diagnostic plots for observed cell profiles. |
| [`mlp_classifier_space.py`](mlp_classifier_space.py) | Train an MLP and aggregate the hidden activations of observed cells. |
| [`norman_study.py`](norman_study.py) | Reproduce the observed-cell data analysis in the Norman tutorial. |
| [`pertpy_datasets.py`](pertpy_datasets.py) | Read the frozen public example assets used in pertpy 1.5.1 tutorials. |
| [`perturbation_comparison.py`](perturbation_comparison.py) | Compare fixed observed and estimated cell profiles. |
| [`perturbation_spaces.py`](perturbation_spaces.py) | Summarize observed perturbations as profiles and compare their clusters. |
| [`pseudobulk.py`](pseudobulk.py) | Aggregate observed cells into sample-level expression or embedding profiles. |
| [`reference_ontologies.py`](reference_ontologies.py) | Open the ontology versions used in the pertpy mapping tutorial. |
| [`sccoda.py`](sccoda.py) | Run scCODA and summarize posterior effects on cell-type composition. |
| [`signature_reversal.py`](signature_reversal.py) | Compare precomputed signed expression signatures with weighted connectivity. |
| [`tasccoda.py`](tasccoda.py) | Prepare a cell lineage and fit tree-aggregated compositional abundance. |
| [`tasccoda_visualization.py`](tasccoda_visualization.py) | Prepare lineage tree and UMAP figures for tascCODA composition. |
| [`zhang_study.py`](zhang_study.py) | Reproduce the observed-cohort analysis from pertpy's Zhang tutorial. |

## Domain contract and usage

- Analyze supplied datasets and saved embeddings through the distance, expression, composition, perturbation, annotation, and study owners.
- These outputs describe supplied evidence; they do not establish protected benchmark scores.
- Physical companion files stay in this `_diana` payload. Diana extends its package search paths so established `alphadiana.*` imports remain supported.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
