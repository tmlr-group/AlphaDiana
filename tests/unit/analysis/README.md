# Analysis unit tests

Exercise trajectory parsing, action protocols and evidence-to-report
transformations with saved or constructed inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`action_target_fixtures.py`](action_target_fixtures.py) | Constructed fixed-span fixtures, not human calibration data. |
| [`test_action_annotations.py`](test_action_annotations.py) | 2 test functions covering annotations cache exact request and reject invalid labels; explicit response schema is detached and part of cache identity. |
| [`test_action_protocol_alignment.py`](test_action_protocol_alignment.py) | 7 test functions covering fixed target and context survive exactly without label leakage; reject wrong schema id and labels. |
| [`test_action_report_views.py`](test_action_report_views.py) | 2 test functions covering retry history and latest sample are explicit; views without retries and with missing samples. |
| [`test_analysis_evidence_paths.py`](test_analysis_evidence_paths.py) | 4 test functions covering trace survives rescore in another directory; artifact references cannot escape root. |
| [`test_augur.py`](test_augur.py) | 3 test functions covering seed reproduces fold scores and observation alignment; load uses selected layer and filters plain text labels. |
| [`test_biollm_batch.py`](test_biollm_batch.py) | 2 test functions covering asw preserves nan rule scaling and label selection; legacy asw report reopens from csv. |
| [`test_biollm_clustering_workflow.py`](test_biollm_clustering_workflow.py) | 2 test functions covering saved embedding report retains axes and reopens without input; saved embedding validates labels before clustering. |
| [`test_cell_embedding.py`](test_cell_embedding.py) | 3 test functions covering measure embedding clusters preserves biollm scores; measure embedding clusters rejects missing labels. |
| [`test_cell_line_annotations.py`](test_cell_line_annotations.py) | 3 test functions covering cell line join preserves order and existing annotations; response join keeps original drug labels and preserves repeated pairs. |
| [`test_cell_pair_distances.py`](test_cell_pair_distances.py) | 7 test functions covering energy group path matches the existing euclidean distance; precomputed group bootstrap matches seeded partition. |
| [`test_cinemaot.py`](test_cinemaot.py) | 1 test functions covering cinemaot matching and effect preserve observed cell axes. |
| [`test_composition_visualization.py`](test_composition_visualization.py) | 9 test functions covering stack percentages weight by cell counts; missing count leaves the sample proportions undefined. |
| [`test_compound_annotations.py`](test_compound_annotations.py) | 2 test functions covering lookup requests each nonmissing name once in input order; annotate compounds preserves existing columns and observations. |
| [`test_cytokine_signatures.py`](test_cytokine_signatures.py) | 1 test functions covering cytokine filters include boundary and handle biased wells. |
| [`test_delegated_usage.py`](test_delegated_usage.py) | 2 test functions covering parent tokens are not complete workflow totals; complete exclusive service ledger can cover children. |
| [`test_delivered_observations.py`](test_delivered_observations.py) | 3 test functions covering retain state and numeric override have distinct recorded lineage; invalid recorded controller evidence fails. |
| [`test_dialogue.py`](test_dialogue.py) | 3 test functions covering hlm models score as the response; fit validates cell metadata before mutation. |
| [`test_direct_request_graph.py`](test_direct_request_graph.py) | 7 test functions covering captured single request context and reasoning are linked; repeated response content does not guess attribution. |
| [`test_distribution_distances.py`](test_distribution_distances.py) | 8 test functions covering mmd direct group and bootstrap; featurewise ks and tie behavior. |
| [`test_dose_response.py`](test_dose_response.py) | 6 test functions covering measured distance uses embedding and mean expression uses selected layer; hill fits preserve row order and mark unfit groups. |
| [`test_drug_annotations.py`](test_drug_annotations.py) | 2 test functions covering drug annotation preserves feature order and copy; moa matches case insensitively and masks unconfirmed targets. |
| [`test_drug_interactions.py`](test_drug_interactions.py) | 2 test functions covering dgidb preserves rows and groups in source order; pharmgkb defaults to type and filters relationships. |
| [`test_energy_distance.py`](test_energy_distance.py) | 4 test functions covering pairwise axis order and observed values; invalid requests. |
| [`test_energy_distance_permutation.py`](test_energy_distance_permutation.py) | 4 test functions covering permutation statistics preserve order and correction; layer and embedding permutation have same results. |
| [`test_english_reports.py`](test_english_reports.py) | 4 test functions covering behavior writer preserves evidence and writes one report; synced corpus keeps local source without assuming public reference. |
| [`test_evidence_snapshot.py`](test_evidence_snapshot.py) | 2 test functions covering plugins see one snapshot despite source and projection mutation; snapshot reads result once and retains projected identity. |
| [`test_expression_edger.py`](test_expression_edger.py) | 2 test functions covering edger keeps two fits independent; edger follows near integer and sparse count validation. |
| [`test_expression_ols.py`](test_expression_ols.py) | 2 test functions covering ols design and named contrasts; ols rejects misaligned inputs and zero contrast. |
| [`test_expression_predictions.py`](test_expression_predictions.py) | 4 test functions covering scores follow cell type and prediction order; regression keeps feature order and selected score. |
| [`test_expression_pydeseq2.py`](test_expression_pydeseq2.py) | 3 test functions covering pydeseq2 reuses fit and preserves count layer; pydeseq2 validates counts and sample design. |
| [`test_expression_statsmodels.py`](test_expression_statsmodels.py) | 3 test functions covering glm contrasts use statsmodels link and feature order; mixed model preserves degenerate feature and group order. |
| [`test_expression_tests.py`](test_expression_tests.py) | 7 test functions covering paired tests align shuffled rows by id and use selected layer; incomplete or ambiguous pairs raise. |
| [`test_figure_category_labels.py`](test_figure_category_labels.py) | 5 test functions covering grouped bars keep larger later groups visible; exported bar preserves measured category labels. |
| [`test_gantt_timing.py`](test_gantt_timing.py) | 7 test functions covering nested parent span is displayed but not parallel work; real parallel windows and boundary touching are distinct. |
| [`test_gene_set_enrichment.py`](test_gene_set_enrichment.py) | 8 test functions covering overrepresentation uses measured universe and corrects each cluster; nested selection uses first definition for duplicate names. |
| [`test_gene_set_scores.py`](test_gene_set_scores.py) | 5 test functions covering gene set scores follow the cell axis; small seurat gene pool produces finite scores. |
| [`test_general_analysis.py`](test_general_analysis.py) | 14 test functions covering judge requires user configuration and validates url; scorer rejects non boolean judgments. |
| [`test_group_distance_permutation.py`](test_group_distance_permutation.py) | 5 test functions covering permutation preserves contrast rows and order; compare distance scaled uses original reference in denominator. |
| [`test_group_distances.py`](test_group_distances.py) | 6 test functions covering pairwise and one sided r2 keep direction and order; bootstrap self distance and population variance. |
| [`test_harbor_native.py`](test_harbor_native.py) | 5 test functions covering existing harbor import reads saved terminus evidence; real terminal feedback belongs to batch not individual commands. |
| [`test_judge_provider_parameters.py`](test_judge_provider_parameters.py) | 1 test functions covering provider controls are explicit and part of cache identity. |
| [`test_llm_action_segmentation.py`](test_llm_action_segmentation.py) | 10 test functions covering default llm chooses boundary one call and never reads fixed targets; protocol reuses every main label rule without fixed target instructions. |
| [`test_logprob_request_attribution.py`](test_logprob_request_attribution.py) | 4 test functions covering stream and json calls keep distinct attribution; tool feedback detection does not search past intervening user. |
| [`test_mcfarland_study.py`](test_mcfarland_study.py) | 6 test functions covering sensitivity keeps log fold change order and fits two bh families; sensitivity reports conflicting measurements. |
| [`test_milo_abundance.py`](test_milo_abundance.py) | 5 test functions covering neighborhood centers and sample axes; subset keeps axes and updates spatial fdr. |
| [`test_milo_expression.py`](test_milo_expression.py) | 3 test functions covering neighborhood expression keeps skipped and filtered rows; one failed neighborhood does not discard other fits. |
| [`test_milo_groups.py`](test_milo_groups.py) | 5 test functions covering neighborhood expression handles dense and sparse; sample and cell annotations follow their own axes. |
| [`test_milo_visualization.py`](test_milo_visualization.py) | 6 test functions covering annotations match neighborhoods and keep input dtypes; graph uses center positions and keeps spatial threshold boundary. |
| [`test_mlp_classifier_space.py`](test_mlp_classifier_space.py) | 1 test functions covering mlp profiles align labels and reproduce a sparse fit. |
| [`test_multimodal_annotations.py`](test_multimodal_annotations.py) | 3 test functions covering image part is transmitted and changes cache identity; empty timeout uses raw evidence and never calls judge. |
| [`test_norman_study.py`](test_norman_study.py) | 5 test functions covering norman programmes preserve observed labels; transfer uses incoming graph weights and reports entropy. |
| [`test_openclaw_native.py`](test_openclaw_native.py) | 2 test functions covering real tools and returns preserve ids and zero usage is unknown; unbound native evidence is not projected. |
| [`test_opencode_agents.py`](test_opencode_agents.py) | 5 test functions covering real aime native message ownership; explicit native delegation and return. |
| [`test_pertpy_datasets.py`](test_pertpy_datasets.py) | 4 test functions covering zip loader reads the named member; local copy and verified cache read the same anndata. |
| [`test_perturbation_efficacy.py`](test_perturbation_efficacy.py) | 10 test functions covering replicate signature respects interleaved rows and copy; signature reports split without controls before writing result. |
| [`test_perturbation_spaces.py`](test_perturbation_spaces.py) | 5 test functions covering feature alignment and metadata; distance axes follow requested groups. |
| [`test_pi_native.py`](test_pi_native.py) | 3 test functions covering real pi models tool result reasoning and tokens reopen; pi rejects changed or misbound external evidence. |
| [`test_provider_capture.py`](test_provider_capture.py) | 4 test functions covering captured usage joins by identity not line order; duplicate provider identity is rejected. |
| [`test_pseudobulk.py`](test_pseudobulk.py) | 2 test functions covering pseudobulk preserves axes values and constant metadata; embedding pseudobulk retains named components. |
| [`test_request_entropy.py`](test_request_entropy.py) | 2 test functions covering entropy uses observed request boundaries and survives rescoring; missing sidecar is missing not zero entropy. |
| [`test_resource_usage.py`](test_resource_usage.py) | 7 test functions covering selected session excludes unrelated runtime requests; incomplete or unverified session does not become partial total. |
| [`test_saved_bio_episode.py`](test_saved_bio_episode.py) | 7 test functions covering structured report export needs no plotting runtime; originals verify identity hashes pages and repeated outputs. |
| [`test_sccoda.py`](test_sccoda.py) | 5 test functions covering counts keep composite samples and align external covariates; automatic reference uses raw counts before replacing zeros. |
| [`test_signature_reversal.py`](test_signature_reversal.py) | 4 test functions covering connectivity uses tie groups and saves query; unmatched query arm leaves existing results untouched. |
| [`test_sweagent_native.py`](test_sweagent_native.py) | 5 test functions covering native swe model turns tools and measured tokens; standalone tool record is not an extra model response. |
| [`test_tasccoda.py`](test_tasccoda.py) | 6 test functions covering prepare keeps cell types and reference ancestors; fixed lineage can contain unused cell types. |
| [`test_tasccoda_visualization.py`](test_tasccoda_visualization.py) | 5 test functions covering tree effect data keeps postorder and distinguishes matching root; umap effect data preserves cells and fit. |
| [`test_task_bound_capture.py`](test_task_bound_capture.py) | 15 test functions covering capture rejects wrong binding; capture rejects duplicate calls and malformed context. |
| [`test_terminal_flow.py`](test_terminal_flow.py) | 7 test functions covering real native verifier feedback and output binding; captured terminal context has ten requests not eleven. |
| [`test_terminal_native.py`](test_terminal_native.py) | 7 test functions covering captured terminal usage and graph reconcile service; terminal usage never accepts unbound or partial session. |
| [`test_wasserstein_distance.py`](test_wasserstein_distance.py) | 1 test functions covering wasserstein regularized cost and group axis. |
| [`test_workflow.py`](test_workflow.py) | 20 test functions covering parallel work is not elapsed time; failure retry rescore and backoff. |
| [`test_workflow_compatibility.py`](test_workflow_compatibility.py) | 10 test functions covering malformed optional sidecar preserves result; nullable legacy sequences are readable. |
| [`test_workflow_projection.py`](test_workflow_projection.py) | 6 test functions covering workflow sidecar is frozen before any plugin; workspace and declared native alias remain identical. |
| [`test_zhang_study.py`](test_zhang_study.py) | 2 test functions covering treatment distances keep only shared clusters and align group order; distance figures share color scale. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/analysis` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
