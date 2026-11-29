# Bio Expression-Profile Prediction (`bio_profile_pred`)

`bio_profile_pred` is a parallel, protected evaluation track for transcriptional perturbation **expression-profile prediction** across five Perturb-seq datasets: the four existing PerturbHD cell lines (Replogle K562 essential, Replogle RPE1 essential, Nadig HepG2, Nadig Jurkat) plus Norman (2019) K562.

Metric definitions follow the original **`cell-gears==0.1.2`** and **Virtual Cell Challenge (`cell-eval`)** implementations rather than unreviewed preprint prose.

---

## How this track differs from the PerturbHD ranking task

| Dimension | PerturbHD ranking (`bio_perturb_hd`) | Expression-profile prediction (`bio_profile_pred`) |
|---|---|---|
| Submission shape | Scalar `hit_score` per `(pert, pheno)` row (`RankingSubmission`) | Full predicted mean expression vector $\hat{\mu}_p \in \mathbb{R}^G$ per perturbation (`ProfileSubmission`) |
| Protected ground truth | Boolean `hit`, `mean_effect`, `hit_threshold` | `true_profiles` ($\mu_p$), `ctrl_mean` ($\mu_{\text{ctrl}}$), `train_mean`, `de_indices` |
| Metrics | `recall_at_budget` (0.05), `recall_at_fdr` (0.20) | `p_delta_top20`, `all_gene_pearson` (contrast only), `mae`, `pds`, `des` (`deferred`), `Δmean` |
| Implementation boundary | Ranking schemas, metrics, evaluator image, task snapshots and public mappings | Separate profile modules (`profile_*.py`, `data_preprocess/bio/profile/`) |
| Sandbox payload cap | 16 MiB input / 64 KiB output (`1g` memory) | 512 MiB total serialized input (sized for full-precision `initial` + `final` two-submission batches up to 2,000 × 5,045 genes at ~383.5 MB; up to 4 submissions and 60M scalars allowed within 512 MiB, preflighted before ledger claim) / 64 KiB output (`4g` memory) |

---

## Task definition & protected evaluation boundary

- **Public task contract (`ProfileTaskPackage`)** exposes:
  - `unit_id`, `dataset_id`, `cell_line`, `split`, `seed`;
  - `gene_axis_digest` (SHA-256 of the compact UTF-8 JSON array of ordered gene
    names, matching `state_models/README.md`) and `n_genes`;
  - ordered `evaluation_index` (held-out perturbation IDs),
    `train_perturbation_ids`, and `combinatorial_perturbation_ids` (kept for
    future combinatorial splits);
  - `de_selection_method` (default `"ttest"`) and `de_exclude_dropouts`
    (default `false`), both bound into `evaluator_contract_digest`;
  - contract digests.

  No ground-truth vectors or DE indices appear in the public package. Importing
  `ProfileTaskPackage` or `ProfileEvaluatorBinding` loads Pydantic data models
  only, without `numpy` or `scipy`.
- **Submission validation (`ProfileSubmission`)** checks:
  - exact gene-axis digest match;
  - finite real-valued vectors of length `n_genes`;
  - exact perturbation coverage (no missing, extra or duplicate perturbations).

  Constant predicted rows such as all-zeros are permitted; during aggregate
  evaluation they score `0.0` on both `p_delta_top20` and `all_gene_pearson`
  instead of failing after budget or ledger claims.
- **Protected evaluator (`profile_entrypoint.py`)**: ground truth lives only
  inside the digest-pinned OCI evaluator image
  (`/opt/profile-pred/evaluator-bundle.json`), built by
  `alphadiana/data_preprocess/bio/profile/evaluator_image.py` following
  `perturbhd/evaluator_image.py`.
- **Anti-leakage controls**:
  - Returns **aggregate metrics only** (never per-perturbation scores or vectors).
  - Enforces a claim-before-run validation call budget (`max_calls: 16`, no refund on failure).
  - Reuses `TestOnceLedger` via `FinalProfileEvaluationBundle`, so final test
    evaluation runs exactly once per `(task_package, evaluator_binding)` scope.
    It first preflights serialized byte limits, submission count (`<= 4`) and
    total decoded scalar entries (`<= 60,000,000`).

---

## Metric definitions

For each held-out perturbation $p \in \{1, \dots, N\}$ ($N \ge 2$) on a shared gene axis of length $G$, let $\mu_{\text{ctrl}}, \mu_p, \hat{\mu}_p \in \mathbb{R}^G$ denote control mean, true post-perturbation mean, and predicted post-perturbation mean, with shifts $\Delta_p = \mu_p - \mu_{\text{ctrl}}$ and $\hat{\Delta}_p = \hat{\mu}_p - \mu_{\text{ctrl}}$.

1. **Top-$k$ DE Delta Pearson (`p_delta_top20` / `profile_delta_pearson`, primary)**
   $$\rho_{\Delta, p} = \text{Pearson}\!\left(\hat{\Delta}_p[I_p],\; \Delta_p[I_p]\right)$$
   where $I_p$ ($|I_p| = k = 20$) contains the protected top-$k$ DE indices sealed
   into the evaluator bundle. The `ttest` contract requires reference indices at
   bundle construction; `abs_delta` derives or verifies them from protected means.
   - **Default `"ttest"` contract** (`PROFILE_EVALUATOR_CONTRACT_DIGEST`),
     following `cell-gears==0.1.2` (`gears/data_utils.py::get_DE_genes` and
     `gears/inference.py` over `batch.de_idx`):
     - selects the top-20 DE genes straight from the Welch two-sample t-test
       $|t|$ ranking (`rank_genes_groups(..., method='t-test', rankby_abs=True)`)
       on single-cell ground truth;
     - does **not** exclude dropout genes (`de_exclude_dropouts = false`),
       matching GEARS' headline Pearson-delta metric (GEARS' secondary
       `top_non_dropout_de_20` / `top_non_zero_de_20` variants exist for
       dropout-filtered analysis);
     - `build_protected_profile_bundle` requires explicit reference `de_indices`
       computed with the matching `exclude_dropouts` policy.
   - **Mean-only bundles** must declare `de_selection_method="abs_delta"`, which
     yields a distinct `evaluator_contract_digest` (via
     `profile_evaluator_contract_digest`). They rank by
     $|\mu_p - \mu_{\text{ctrl}}|$ with the declared `de_exclude_dropouts`
     policy and deterministic ascending-index tie-breaking.
   - Pure function `delta_pearson_topk(...)` raises `ValueError` on constant vectors by default; inside aggregate/baseline evaluation, zero-variance predicted deltas (such as `cell_mean` where $\hat{\Delta}_p = 0$) evaluate to `0.0` (matching `cell-gears` and `gears_perturb`).

2. **All-Gene Pearson (`all_gene_pearson` / `profile_all_gene_pearson`, contrast only — misleading)**
   $$\rho_{\text{all}, p} = \text{Pearson}(\hat{\mu}_p,\; \mu_p)$$
   - Pure function `all_gene_pearson(...)` raises `ValueError` on constant vectors by default; inside aggregate evaluation, constant predicted vectors (such as an all-zero fallback row) evaluate to `0.0` so valid finite submissions never fail after consuming validation or test-once claims.
   > [!WARNING]
   > Retained solely as a contrast metric. Baseline gene-to-gene expression variance dominates perturbation effects, so the trivial `cell_mean` baseline scores near `1.0` despite predicting zero perturbation shift.

3. **Mean Absolute Error (`mae` / `profile_mae`, lower is better)**
   $$\text{MAE}_p = \frac{1}{G} \sum_{g=1}^{G} \left| \hat{\mu}_{p, g} - \mu_{p, g} \right|$$

4. **Perturbation Discrimination Score (`pds` / `profile_pds`)**
   For each perturbation $p$, compute L1 distances $d(p, q) = \|\hat{\Delta}_p - \Delta_q\|_1$ across all $N$ held-out truths $q \in \{1, \dots, N\}$. Using exact all-order expected rank for ties ($n_{\text{less}} = |\{q \ne p : d(p, q) < d(p, p)\}|$, $n_{\text{tie}} = |\{q \ne p : d(p, q) = d(p, p)\}|$):
   $$\text{PDS}_p = 1 - \frac{n_{\text{less}} + n_{\text{tie}} / 2}{N - 1} \in [0, 1]$$
   Perfect retrieval scores `1.0`; chance — and any predictor that outputs the same profile for every perturbation (`cell_mean` or `train_mean`) — averages to `0.5`.

5. **Differential Expression Score (`des` / `profile_des`) — `deferred`**
   - Pure F1 overlap `des(true_de_set, pred_de_set)` $= \frac{2 |T \cap P|}{|T| + |P|}$ is implemented and unit-tested in `profile_metrics.py`.
   - Marked **`deferred`** (`des: null, des_status: "deferred"`) in
     `bio_profile_pred.yaml` and `profile_entrypoint.py`: evaluator bundles and
     `ProfileSubmission` carry aggregated mean expression vectors, not the
     single-cell matrices that Wilcoxon rank-sum DE calling on predictions
     requires.

6. **Percent Improvement over Baseline (`Δmean` / `profile_delta_mean`)**
   $$\Delta\text{mean}(m, b) = \begin{cases} 100 \cdot \dfrac{m - b}{|b|} & \text{(higher is better)} \\[6pt] 100 \cdot \dfrac{b - m}{|b|} & \text{(lower is better, e.g. MAE)} \end{cases}$$
   Never divides silently by zero: `improvement_over_baseline` raises `ValueError` by default when $b = 0$ (and returns `None` in evaluator wire output when comparing against zero baselines such as `cell_mean`'s `p_delta_top20 = 0.0`).

### Fixed two-level aggregation

1. Compute every metric per held-out perturbation.
2. Macro-average uniformly across perturbations within each dataset/cell line (`evaluate_profile_predictions`).
3. Macro-average uniformly across datasets/cell lines (`macro_average_datasets`).

---

## Baselines: `cell_mean` vs `train_mean`

Both baselines are computed inside the protected evaluator image and returned alongside candidate aggregates:

- **`cell_mean`** predicts $\hat{\mu}_p = \mu_{\text{ctrl}}$ (the unperturbed control mean) for every held-out perturbation. Captures baseline gene expression levels only ($\hat{\Delta}_p = 0$), yielding high `all_gene_pearson`, `p_delta_top20 = 0.0`, and `pds = 0.5`.
- **`train_mean`** predicts $\hat{\mu}_p = \frac{1}{|P_{\text{train}}|} \sum_{q \in P_{\text{train}}} \mu_q$ (the mean across training-set perturbation profiles) for every held-out perturbation. Captures the generic perturbation shift shared across training perturbations (so `p_delta_top20 > 0`), while still outputting an identical vector for every perturbation (`pds = 0.5`).

### Measured Norman (`seed=42`, single-gene split) baseline values

Measured on the pinned `norman.zip` (`perturb_processed.h5ad`, 5,045 genes):

- Split: `train=103`, `val=14`, `test=35` single-gene perturbations; `131`
  double perturbations kept for future combinatorial splits.
- Contract: primary (`de_selection_method="ttest"`, `de_exclude_dropouts=False`),
  verified on `152/152` perturbations and `3,040/3,040` ordered genes against
  `cell-gears==0.1.2` `get_DE_genes` `rank_genes_groups_cov_all[:20]`.
- Secondary check: `exclude_dropouts=True` verified `152/152` against
  `get_dropout_non_zero_genes` `top_non_dropout_de_20`; there `train_mean`
  `p_delta_top20` is `0.5531`.

| Baseline | `p_delta_top20` (↑) | `all_gene_pearson` (contrast) | `mae` (↓) | `pds` (↑) | `des` |
|---|---:|---:|---:|---:|---|
| `cell_mean` | `0.0000` | `0.9920` | `0.0130` | `0.5000` | `deferred` |
| `train_mean` | `0.4850` | `0.9935` | `0.0124` | `0.5000` | `deferred` |

---

## Datasets, splits, and out-of-scope follow-ups

- **Source registry and verification**:
  - `alphadiana/data_preprocess/bio/profile/source_registry_v1.json` pins exact
    URIs, byte sizes and SHA-256 digests for K562, RPE1, HepG2, Jurkat and
    Norman (`norman.zip` + inner `perturb_processed.h5ad`).
  - `verify_profile_dataset_source(...)` checks the raw `.h5ad` or `norman.zip`
    byte size and SHA-256 on single `O_NOFOLLOW` file descriptors. For the
    archive it also checks both the zipped `.h5ad` stream and
    `extracted_h5ad_path` against `inner_h5ad_sha256`, recording
    `extracted_h5ad_verified=True`. It returns a `ProfileSourceVerification`.
  - `build_split_generation_receipt(...)` emits a `"passed"` receipt only when
    that verification is bound into
    `generate_single_gene_split(..., source_verification=...)` for all 5
    datasets at their fixed `PROFILE_DEFAULT_SEEDS` (with
    `extracted_h5ad_verified=True` required for archive sources).
- **Splits**:
  - Fixed-seed single-gene splits (`seed=42`, matching `cell-gears==0.1.2`
    `DataSplitter.get_simulation_split_single` across both the `0.75` outer and
    `0.90` inner stages), recorded in `ProfileSplitGenerationReceipt`, with
    gene-level disjointness across `train`/`val`/`test`.
  - Upstream `cell-gears` recognizes `"G+ctrl"` and `"ctrl+G"` with a literal
    `"ctrl"`. `classify_perturbation` also accepts bare gene symbols (`"G"`) and
    `"non-targeting"` / `"control"` tokens, so the same split protocol applies
    to the four Replogle/Nadig single-gene datasets.
  - Norman double perturbations are kept in `combinatorial_perturbation_ids` and
    excluded from primary single-gene evaluation.
- **Explicitly out of scope**: combinatorial splits stratified by interaction type, cross-cell-line transfer splits, chemical perturbation, representation tasks, `energy_distance`, and scGPT/GEARS model bindings.
