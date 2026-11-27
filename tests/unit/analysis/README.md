# Analysis unit tests

Exercise trajectory parsing, action protocols and evidence-to-report
transformations with saved or constructed inputs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`action_target_fixtures.py`](action_target_fixtures.py) | Constructed fixed-span fixtures, not human calibration data. |
| [`test_action_annotations.py`](test_action_annotations.py) | Checks annotations cache exact request and reject invalid labels; explicit response schema is detached and part of cache identity. |
| [`test_action_protocol_alignment.py`](test_action_protocol_alignment.py) | Checks fixed target and context survive exactly without label leakage; reject wrong schema id and labels. |
| [`test_action_report_views.py`](test_action_report_views.py) | Checks retry history and latest sample are explicit; views without retries and with missing samples. |
| [`test_analysis_evidence_paths.py`](test_analysis_evidence_paths.py) | Checks trace survives rescore in another directory; artifact references cannot escape root. |
| [`test_augur.py`](test_augur.py) | Checks seed reproduces fold scores and observation alignment; load uses selected layer and filters plain text labels. |
| [`test_biollm_batch.py`](test_biollm_batch.py) | Checks asw preserves nan rule scaling and label selection; legacy asw report reopens from csv. |
| [`test_biollm_clustering_workflow.py`](test_biollm_clustering_workflow.py) | Checks saved embedding report retains axes and reopens without input; saved embedding validates labels before clustering. |
| [`test_cell_embedding.py`](test_cell_embedding.py) | Checks measure embedding clusters preserves biollm scores; measure embedding clusters rejects missing labels. |
| [`test_cell_line_annotations.py`](test_cell_line_annotations.py) | Checks cell line join preserves order and existing annotations; response join keeps original drug labels and preserves repeated pairs. |
| [`test_cell_pair_distances.py`](test_cell_pair_distances.py) | Checks energy group path matches the existing euclidean distance; precomputed group bootstrap matches seeded partition. |
| [`test_cinemaot.py`](test_cinemaot.py) | Checks cinemaot matching and effect preserve observed cell axes. |
| [`test_composition_visualization.py`](test_composition_visualization.py) | Checks stack percentages weight by cell counts; missing count leaves the sample proportions undefined. |
| [`test_compound_annotations.py`](test_compound_annotations.py) | Checks lookup requests each nonmissing name once in input order; annotate compounds preserves existing columns and observations. |
| [`test_cytokine_signatures.py`](test_cytokine_signatures.py) | Checks cytokine filters include boundary and handle biased wells. |
| [`test_delegated_usage.py`](test_delegated_usage.py) | Checks parent tokens are not complete workflow totals; complete exclusive service ledger can cover children. |
| [`test_delivered_observations.py`](test_delivered_observations.py) | Checks retain state and numeric override have distinct recorded lineage; invalid recorded controller evidence fails. |
| [`test_dialogue.py`](test_dialogue.py) | Checks hlm models score as the response; fit validates cell metadata before mutation. |
| [`test_direct_request_graph.py`](test_direct_request_graph.py) | Checks captured single request context and reasoning are linked; repeated response content does not guess attribution. |
| [`test_distribution_distances.py`](test_distribution_distances.py) | Checks mmd direct group and bootstrap; featurewise ks and tie behavior. |
| [`test_dose_response.py`](test_dose_response.py) | Checks measured distance uses embedding and mean expression uses selected layer; hill fits preserve row order and mark unfit groups. |
| [`test_drug_annotations.py`](test_drug_annotations.py) | Checks drug annotation preserves feature order and copy; moa matches case insensitively and masks unconfirmed targets. |
| [`test_drug_interactions.py`](test_drug_interactions.py) | Checks dgidb preserves rows and groups in source order; pharmgkb defaults to type and filters relationships. |
| [`test_energy_distance.py`](test_energy_distance.py) | Checks pairwise axis order and observed values; invalid requests. |
| [`test_energy_distance_permutation.py`](test_energy_distance_permutation.py) | Checks permutation statistics preserve order and correction; layer and embedding permutation have same results. |
| [`test_english_reports.py`](test_english_reports.py) | Checks behavior writer preserves evidence and writes one report; synced corpus keeps local source without assuming public reference. |
| [`test_evidence_snapshot.py`](test_evidence_snapshot.py) | Checks plugins see one snapshot despite source and projection mutation; snapshot reads result once and retains projected identity. |
| [`test_expression_edger.py`](test_expression_edger.py) | Checks edger keeps two fits independent; edger follows near integer and sparse count validation. |
| [`test_expression_ols.py`](test_expression_ols.py) | Checks ols design and named contrasts; ols rejects misaligned inputs and zero contrast. |
| [`test_expression_predictions.py`](test_expression_predictions.py) | Checks scores follow cell type and prediction order; regression keeps feature order and selected score. |
| [`test_expression_pydeseq2.py`](test_expression_pydeseq2.py) | Checks pydeseq2 reuses fit and preserves count layer; pydeseq2 validates counts and sample design. |
| [`test_expression_statsmodels.py`](test_expression_statsmodels.py) | Checks glm contrasts use statsmodels link and feature order; mixed model preserves degenerate feature and group order. |
| [`test_expression_tests.py`](test_expression_tests.py) | Checks paired tests align shuffled rows by id and use selected layer; incomplete or ambiguous pairs raise. |
| [`test_figure_category_labels.py`](test_figure_category_labels.py) | Checks grouped bars keep larger later groups visible; exported bar preserves measured category labels. |
| [`test_gantt_timing.py`](test_gantt_timing.py) | Checks nested parent span is displayed but not parallel work; real parallel windows and boundary touching are distinct. |
| [`test_gene_set_enrichment.py`](test_gene_set_enrichment.py) | Checks overrepresentation uses measured universe and corrects each cluster; nested selection uses first definition for duplicate names. |
| [`test_gene_set_scores.py`](test_gene_set_scores.py) | Checks gene set scores follow the cell axis; small seurat gene pool produces finite scores. |
| [`test_general_analysis.py`](test_general_analysis.py) | Judge admission and lifecycle, entropy/resource/reliability denominators, failure/action annotations, renderer behavior, and run comparisons. |
| [`test_group_distance_permutation.py`](test_group_distance_permutation.py) | Checks permutation preserves contrast rows and order; compare distance scaled uses original reference in denominator. |
| [`test_group_distances.py`](test_group_distances.py) | Checks pairwise and one sided r2 keep direction and order; bootstrap self distance and population variance. |
| [`test_harbor_native.py`](test_harbor_native.py) | Checks existing harbor import reads saved terminus evidence; real terminal feedback belongs to batch not individual commands. |
| [`test_judge_provider_parameters.py`](test_judge_provider_parameters.py) | Checks provider controls are explicit and part of cache identity. |
| [`test_llm_action_segmentation.py`](test_llm_action_segmentation.py) | Checks default llm chooses boundary one call and never reads fixed targets; protocol reuses every main label rule without fixed target instructions. |
| [`test_logprob_request_attribution.py`](test_logprob_request_attribution.py) | Checks stream and json calls keep distinct attribution; tool feedback detection does not search past intervening user. |
| [`test_mcfarland_study.py`](test_mcfarland_study.py) | Checks sensitivity keeps log fold change order and fits two bh families; sensitivity reports conflicting measurements. |
| [`test_milo_abundance.py`](test_milo_abundance.py) | Checks neighborhood centers and sample axes; subset keeps axes and updates spatial fdr. |
| [`test_milo_expression.py`](test_milo_expression.py) | Checks neighborhood expression keeps skipped and filtered rows; one failed neighborhood does not discard other fits. |
| [`test_milo_groups.py`](test_milo_groups.py) | Checks neighborhood expression handles dense and sparse; sample and cell annotations follow their own axes. |
| [`test_milo_visualization.py`](test_milo_visualization.py) | Checks annotations match neighborhoods and keep input dtypes; graph uses center positions and keeps spatial threshold boundary. |
| [`test_mlp_classifier_space.py`](test_mlp_classifier_space.py) | Checks mlp profiles align labels and reproduce a sparse fit. |
| [`test_multimodal_annotations.py`](test_multimodal_annotations.py) | Checks image part is transmitted and changes cache identity; empty timeout uses raw evidence and never calls judge. |
| [`test_norman_study.py`](test_norman_study.py) | Checks norman programmes preserve observed labels; transfer uses incoming graph weights and reports entropy. |
| [`test_openclaw_native.py`](test_openclaw_native.py) | Checks real tools and returns preserve ids and zero usage is unknown; unbound native evidence is not projected. |
| [`test_opencode_agents.py`](test_opencode_agents.py) | Checks real aime native message ownership; explicit native delegation and return. |
| [`test_pertpy_datasets.py`](test_pertpy_datasets.py) | Checks zip loader reads the named member; local copy and verified cache read the same anndata. |
| [`test_perturbation_efficacy.py`](test_perturbation_efficacy.py) | Checks replicate signature respects interleaved rows and copy; signature reports split without controls before writing result. |
| [`test_perturbation_spaces.py`](test_perturbation_spaces.py) | Checks feature alignment and metadata; distance axes follow requested groups. |
| [`test_pi_native.py`](test_pi_native.py) | Checks real pi models tool result reasoning and tokens reopen; pi rejects changed or misbound external evidence. |
| [`test_provider_capture.py`](test_provider_capture.py) | Checks captured usage joins by identity not line order; duplicate provider identity is rejected. |
| [`test_pseudobulk.py`](test_pseudobulk.py) | Checks pseudobulk preserves axes values and constant metadata; embedding pseudobulk retains named components. |
| [`test_request_entropy.py`](test_request_entropy.py) | Checks entropy uses observed request boundaries and survives rescoring; missing sidecar is missing not zero entropy. |
| [`test_resource_usage.py`](test_resource_usage.py) | Checks selected session excludes unrelated runtime requests; incomplete or unverified session does not become partial total. |
| [`test_saved_bio_episode.py`](test_saved_bio_episode.py) | Checks structured report export needs no plotting runtime; originals verify identity hashes pages and repeated outputs. |
| [`test_sccoda.py`](test_sccoda.py) | Checks counts keep composite samples and align external covariates; automatic reference uses raw counts before replacing zeros. |
| [`test_signature_reversal.py`](test_signature_reversal.py) | Checks connectivity uses tie groups and saves query; unmatched query arm leaves existing results untouched. |
| [`test_sweagent_native.py`](test_sweagent_native.py) | Checks native swe model turns tools and measured tokens; standalone tool record is not an extra model response. |
| [`test_tasccoda.py`](test_tasccoda.py) | Checks prepare keeps cell types and reference ancestors; fixed lineage can contain unused cell types. |
| [`test_tasccoda_visualization.py`](test_tasccoda_visualization.py) | Checks tree effect data keeps postorder and distinguishes matching root; umap effect data preserves cells and fit. |
| [`test_task_bound_capture.py`](test_task_bound_capture.py) | Checks capture rejects wrong binding; capture rejects duplicate calls and malformed context. |
| [`test_terminal_flow.py`](test_terminal_flow.py) | Checks real native verifier feedback and output binding; captured terminal context has ten requests not eleven. |
| [`test_terminal_native.py`](test_terminal_native.py) | Checks captured terminal usage and graph reconcile service; terminal usage never accepts unbound or partial session. |
| [`test_wasserstein_distance.py`](test_wasserstein_distance.py) | Checks wasserstein regularized cost and group axis. |
| [`test_workflow.py`](test_workflow.py) | Saved workflow graphs, timing, retries, resume costs, adapter projection, evidence preservation, and incomplete or unknown resource accounting. |
| [`test_workflow_compatibility.py`](test_workflow_compatibility.py) | Legacy workflow graphs, exact attempt selection, malformed sidecar isolation, rescored external usage, and unscored continuous outcomes. |
| [`test_workflow_projection.py`](test_workflow_projection.py) | Frozen workflow evidence, attempt identities, workspace boundaries, external-file hashes, and safe disposable analysis projections. |
| [`test_zhang_study.py`](test_zhang_study.py) | Checks treatment distances keep only shared clusters and align group order; distance figures share color scale. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/analysis` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
