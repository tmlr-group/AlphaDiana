# GEARS Perturbation Benchmark (`gears_perturb`)

`gears_perturb` evaluates single- and multi-gene transcriptional perturbation
prediction on the Norman et al. (2019) K562 Perturb-seq dataset:
`split="simulation"`, `seed=42`, `default_pert_graph=False`, $G=5045$ genes,
and $N=103$ unique test perturbations across `unseen_single`, `combo_seen0`,
`combo_seen1` and `combo_seen2`.

## Data isolation contract

Public task inputs, agent outputs and private ground truth are bound by a
semantic contract instead of full-file SHA-256 hashes of large data or
checkpoint files. No hash strings need to be written in the YAML configs.

1. **Benchmark (`gears_perturb`)**
   - Reads `public_manifest.json` (`schema: "gears-perturb-public-v1"`) and
     ensures no private ground-truth fields are present.
   - Validates `gene_names`, `candidate_perts`, `pert_subtypes` and the control
     baseline anchor `ctrl_mean`.
   - Computes a deterministic `semantic_contract_id` over
     `(dataset_name, split, seed, gene_names, candidate_perts)` and sets
     `ground_truth=None`.
2. **Agent (`gears`)** supports `predictor_mode` in
   `("gears", "cell_mean", "train_mean")`. It:
   - verifies `task.ground_truth is None`;
   - validates `semantic_contract_id` and split coordinates against
     `registry.json` (`schema: "gears-perturb-registry-v1"`);
   - checks the `predictor_mode` token embedded in `predictions.npz`, which
     prevents stale or cross-mode artifact mix-ups;
   - verifies gene/perturbation axis ordering and numerical finiteness;
   - computes a bounded-I/O `fast_artifact_fingerprint`
     (`file_size + head/tail 64KB`, at most 128 KB read).
3. **Scorer (`gears_perturb`)** verifies `semantic_contract_id`,
   `fast_artifact_fingerprint` and the statistical normalization anchor
   (`np.allclose(public_ctrl_mean, private_ctrl_mean)`), then computes:

   | Metric | Definition |
   | --- | --- |
   | `p_delta_top20` (primary) | Mean Pearson correlation between the predicted effect $\Delta^{\text{pred}}_p = \mu^{\text{pred}}_p - \mu^{\text{ctrl}}$ and the true effect $\Delta^{\text{true}}_p = \mu^{\text{true}}_p - \mu^{\text{ctrl}}$ on the top-20 differentially expressed (DE) genes per perturbation. Defined as `0.0` when the predicted delta has zero variance (e.g. `cell_mean`). |
   | `all_gene_pearson` | Mean Pearson correlation between $\mu^{\text{pred}}_p$ and $\mu^{\text{true}}_p$ across all 5,045 genes. |
   | `mae` | Mean absolute error across all 5,045 genes. |
   | `mse_top20` | Mean squared error on the top-20 DE genes per perturbation. |

## Configuration and Execution

Diana stores the preset [Bio experiment configurations](../../../../configs/experiments/bio/README.md)
under `configs/experiments/bio/`.

- `configs/experiments/bio/norman_seed42_gears.yaml`
- `configs/experiments/bio/norman_seed42_cell_mean.yaml`
- `configs/experiments/bio/norman_seed42_train_mean.yaml`

Validate and execute via `alphadiana.command_api` (or `python -m alphacore_cli.evaluation.commands`):

```bash
python -m alphacore_cli.evaluation.commands validate configs/experiments/bio/norman_seed42_gears.yaml
python -m alphacore_cli.evaluation.commands run      configs/experiments/bio/norman_seed42_gears.yaml
python -m alphacore_cli.evaluation.commands run      configs/experiments/bio/norman_seed42_cell_mean.yaml
python -m alphacore_cli.evaluation.commands run      configs/experiments/bio/norman_seed42_train_mean.yaml
```

## Norman (`simulation` split, `seed=42`) Evaluation Summary

| Predictor Mode | `score_status` | `p_delta_top20` (↑) | `all_gene_pearson` (↑) | `mae` (↓) | `mse_top20` (↓) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`gears`** | `valid_scored` | **0.7075** | **0.9884** | 0.0287 | **0.1789** |
| **`train_mean`** | `valid_scored` | 0.5994 | 0.9872 | **0.0174** | 0.3410 |
| **`cell_mean`** | `valid_scored` | **0.0000** | 0.9825 | 0.0198 | 0.4592 |

### Breakdown by Perturbation Subtype (`p_delta_top20` / `mse_top20`)

| Subtype | Count | `gears` | `train_mean` | `cell_mean` |
| :--- | :---: | :---: | :---: | :---: |
| `unseen_single` | 26 | **0.5834** / **0.1752** | 0.4782 / 0.2171 | 0.0000 / 0.2874 |
| `combo_seen0` | 5 | **0.6699** / **0.0613** | 0.6057 / 0.1781 | 0.0000 / 0.2717 |
| `combo_seen1` | 55 | **0.7357** / **0.1965** | 0.6392 / 0.3890 | 0.0000 / 0.5255 |
| `combo_seen2` | 17 | **0.8173** / **0.1623** | 0.6542 / 0.4233 | 0.0000 / 0.5626 |
