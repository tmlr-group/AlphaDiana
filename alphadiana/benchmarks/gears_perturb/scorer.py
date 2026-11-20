"""Native GEARS perturbation scorer using an enhanced semantic contract."""

from __future__ import annotations

import json
import math
from pathlib import Path

from alphadiana.benchmarks.gears_perturb.benchmark import (
    compute_semantic_contract_id,
    fast_artifact_fingerprint,
)
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer


def _scalar_str(arr) -> str:
    if hasattr(arr, "item"):
        return str(arr.item())
    return str(arr)


@register_scorer("gears_perturb")
class GearsPerturbScorer(Scorer):
    """Score GEARS perturbation predictions against frozen private ground truth."""

    @property
    def name(self) -> str:
        return "gears_perturb"

    def setup(self, config: dict) -> None:
        self.config = dict(config)
        for key in (
            "private_manifest",
            "registry_path",
        ):
            if not config.get(key):
                raise ValueError(f"Missing GEARS scorer config: {key}")

        private_path = Path(config["private_manifest"]).expanduser().resolve()
        if not private_path.is_file():
            raise FileNotFoundError(f"Private manifest not found: {private_path}")

        private = json.loads(private_path.read_text(encoding="utf-8"))
        if not isinstance(private, dict) or private.get("schema") != "gears-perturb-private-v1":
            raise ValueError("Invalid GEARS private manifest schema")

        priv_cid = private.get("semantic_contract_id")
        if not isinstance(priv_cid, str) or not priv_cid.strip():
            raise ValueError("Private manifest missing required 'semantic_contract_id'")

        gt_raw = private.get("ground_truth_path")
        if not isinstance(gt_raw, str) or not gt_raw.strip():
            raise ValueError("Private manifest missing ground_truth_path")

        gt_path = Path(gt_raw).expanduser()
        if not gt_path.is_absolute():
            gt_path = (private_path.parent / gt_path).resolve()
        else:
            gt_path = gt_path.resolve()

        if not gt_path.is_file():
            raise FileNotFoundError(f"Private ground truth NPZ not found: {gt_path}")

        expected_gt_fp = private.get("ground_truth_fingerprint")
        if not isinstance(expected_gt_fp, str) or not expected_gt_fp.strip():
            raise ValueError("Private manifest missing required 'ground_truth_fingerprint'")

        gt_fingerprint = fast_artifact_fingerprint(gt_path)
        if expected_gt_fp != gt_fingerprint:
            raise ValueError("Private ground truth NPZ fast fingerprint mismatch")

        registry_path = Path(config["registry_path"]).expanduser().resolve()
        if not registry_path.is_file():
            raise FileNotFoundError(f"Registry file not found: {registry_path}")

        threshold = config.get("pass_threshold", 0.0)
        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not math.isfinite(threshold)
        ):
            raise ValueError("Invalid pass_threshold")

        self.private_path = private_path
        self.private = private
        self.gt_path = gt_path
        self.gt_fingerprint = gt_fingerprint
        self.registry_path = registry_path
        self.threshold = float(threshold)

    def score(self, task, response) -> ScoreResult:
        import numpy as np
        from scipy.stats import pearsonr

        if task.ground_truth is not None:
            raise ValueError("Private truth must not enter Agent tasks")

        for split_key in ("dataset_name", "split", "seed"):
            if split_key in self.private and str(self.private[split_key]) != str(
                task.metadata.get(split_key)
            ):
                raise ValueError(
                    f"Private/public manifest {split_key} mismatch in semantic contract"
                )

        if self.private.get("semantic_contract_id") != task.metadata.get("semantic_contract_id"):
            raise ValueError("Private/public manifest semantic_contract_id mismatch")

        if fast_artifact_fingerprint(self.gt_path) != self.gt_fingerprint:
            raise ValueError("Private ground truth NPZ modified or corrupted at score time")

        registry = json.loads(self.registry_path.read_text(encoding="utf-8"))
        if (
            not isinstance(registry, dict)
            or registry.get("schema") != "gears-perturb-registry-v1"
        ):
            raise ValueError("Invalid GEARS registry schema")

        reg_cid = registry.get("semantic_contract_id")
        if not isinstance(reg_cid, str) or not reg_cid.strip():
            raise ValueError("Registry missing required 'semantic_contract_id'")
        if reg_cid != task.metadata.get("semantic_contract_id"):
            raise ValueError("Registry semantic_contract_id mismatch")

        reg_pred_fp = registry.get("predictions_fingerprint")
        if not isinstance(reg_pred_fp, str) or not reg_pred_fp.strip():
            raise ValueError("Registry missing required 'predictions_fingerprint'")

        answer = response.answer
        if not isinstance(answer, dict):
            raise ValueError("Agent response answer must be a dict")

        for field in (
            "predictions_path",
            "predictions_fingerprint",
            "semantic_contract_id",
            "predictor_mode",
        ):
            if not answer.get(field):
                raise ValueError(f"Missing field in Agent response answer: {field}")

        if answer["semantic_contract_id"] != task.metadata.get("semantic_contract_id"):
            raise ValueError("Response semantic_contract_id does not match task contract")

        if answer["predictor_mode"] != registry.get("predictor_mode"):
            raise ValueError("Response predictor_mode does not match registry predictor_mode")

        pred_path = Path(answer["predictions_path"]).expanduser().resolve()
        reg_pred_path = Path(registry["predictions_path"]).expanduser().resolve()
        if pred_path != reg_pred_path:
            raise ValueError("Response predictions_path does not match registry predictions_path")

        if not pred_path.is_file():
            raise FileNotFoundError(f"Predictions NPZ not found: {pred_path}")

        actual_pred_fp = fast_artifact_fingerprint(pred_path)
        if actual_pred_fp != answer["predictions_fingerprint"]:
            raise ValueError(
                "Predictions NPZ fast fingerprint mismatch against Agent response"
            )
        if actual_pred_fp != reg_pred_fp:
            raise ValueError("Predictions NPZ fast fingerprint mismatch against registry")

        expected_genes = list(task.metadata["gene_names"])
        expected_perts = list(task.metadata["candidate_perts"])
        pert_subtypes = dict(task.metadata.get("pert_subtypes", {}))

        with np.load(self.gt_path, allow_pickle=False) as gt_npz:
            gt_genes = [str(x) for x in gt_npz["gene_names"].tolist()]
            gt_perts = [str(x) for x in gt_npz["pert_names"].tolist()]
            ctrl_mean = np.asarray(gt_npz["ctrl_mean"], dtype=np.float64)
            true_matrix = np.asarray(gt_npz["true_matrix"], dtype=np.float64)
            top20_de_idx = np.asarray(gt_npz["top20_de_idx"], dtype=np.int64)

        if gt_genes != expected_genes:
            raise ValueError("Ground truth gene_names mismatch")
        if gt_perts != expected_perts:
            raise ValueError("Ground truth pert_names mismatch")

        gt_contract_id = compute_semantic_contract_id(
            dataset_name=str(task.metadata["dataset_name"]),
            split=str(task.metadata["split"]),
            seed=int(task.metadata["seed"]),
            gene_names=gt_genes,
            candidate_perts=gt_perts,
        )
        if gt_contract_id != task.metadata.get("semantic_contract_id"):
            raise ValueError("Ground truth coordinate axes do not match task semantic_contract_id")

        # Statistical anchor check: verify public ctrl_mean matches private ground truth ctrl_mean
        pub_ctrl_raw = task.metadata.get("ctrl_mean")
        if pub_ctrl_raw is not None:
            pub_ctrl_mean = np.asarray(pub_ctrl_raw, dtype=np.float64)
            if pub_ctrl_mean.shape != ctrl_mean.shape or not np.allclose(
                pub_ctrl_mean, ctrl_mean, rtol=1e-5, atol=1e-6
            ):
                raise ValueError(
                    "Semantic contract violation: control baseline (ctrl_mean) statistical anchor mismatch"
                )

        if (
            top20_de_idx.ndim != 2
            or top20_de_idx.shape[0] != len(expected_perts)
            or top20_de_idx.shape[1] < 1
            or top20_de_idx.shape[1] > len(expected_genes)
            or int(top20_de_idx.min()) < 0
            or int(top20_de_idx.max()) >= len(expected_genes)
        ):
            raise ValueError("Invalid top20_de_idx shape or out-of-range gene indices")

        with np.load(pred_path, allow_pickle=False) as pred_npz:
            if "predictor_mode" not in pred_npz.files:
                raise ValueError(
                    "Predictions NPZ missing required embedded 'predictor_mode' token"
                )
            embedded_mode = _scalar_str(pred_npz["predictor_mode"])
            if embedded_mode != answer["predictor_mode"]:
                raise ValueError(
                    f"Stale or mismatched predictions NPZ: embedded predictor_mode "
                    f"'{embedded_mode}' != '{answer['predictor_mode']}'"
                )

            if "semantic_contract_id" not in pred_npz.files:
                raise ValueError(
                    "Predictions NPZ missing required embedded 'semantic_contract_id'"
                )
            embedded_cid = _scalar_str(pred_npz["semantic_contract_id"])
            if embedded_cid != answer["semantic_contract_id"]:
                raise ValueError("Predictions NPZ embedded semantic_contract_id mismatch")

            pred_genes = [str(x) for x in pred_npz["gene_names"].tolist()]
            if "pert_names" in pred_npz.files and "pred_matrix" in pred_npz.files:
                pred_perts = [str(x) for x in pred_npz["pert_names"].tolist()]
                pred_matrix = np.asarray(pred_npz["pred_matrix"], dtype=np.float64)
            else:
                pred_perts = [p for p in expected_perts if p in pred_npz.files]
                if len(pred_perts) != len(expected_perts):
                    raise ValueError("Missing perturbations in predictions NPZ")
                pred_matrix = np.vstack(
                    [np.asarray(pred_npz[p], dtype=np.float64) for p in expected_perts]
                )

        if pred_genes != expected_genes:
            raise ValueError("Predicted gene_names order mismatch")
        if pred_perts != expected_perts:
            raise ValueError("Predicted pert_names order mismatch")
        if pred_matrix.shape != true_matrix.shape:
            raise ValueError(
                f"Predicted matrix shape {pred_matrix.shape} != truth {true_matrix.shape}"
            )
        if not np.isfinite(pred_matrix).all():
            raise ValueError("Predictions contain non-finite values (NaN or Inf)")

        p_delta_list: list[float] = []
        all_pearson_list: list[float] = []
        mae_list: list[float] = []
        mse_top20_list: list[float] = []
        by_subtype_rows: dict[str, list[dict[str, float]]] = {}

        for i, pert in enumerate(expected_perts):
            mu_pred = pred_matrix[i]
            mu_true = true_matrix[i]
            delta_pred = mu_pred - ctrl_mean
            delta_true = mu_true - ctrl_mean
            idx = top20_de_idx[i]

            dp_sub = delta_pred[idx]
            dt_sub = delta_true[idx]
            if np.std(dp_sub) < 1e-12 or np.std(dt_sub) < 1e-12:
                r_delta = 0.0
            else:
                r_val = float(pearsonr(dp_sub, dt_sub)[0])
                r_delta = r_val if math.isfinite(r_val) else 0.0

            if np.std(mu_pred) < 1e-12 or np.std(mu_true) < 1e-12:
                r_all = 0.0
            else:
                r_all_val = float(pearsonr(mu_pred, mu_true)[0])
                r_all = r_all_val if math.isfinite(r_all_val) else 0.0

            mae_val = float(np.mean(np.abs(mu_pred - mu_true)))
            mse_top20_val = float(np.mean((mu_pred[idx] - mu_true[idx]) ** 2))

            p_delta_list.append(r_delta)
            all_pearson_list.append(r_all)
            mae_list.append(mae_val)
            mse_top20_list.append(mse_top20_val)

            subtype = pert_subtypes.get(pert, "unknown")
            by_subtype_rows.setdefault(subtype, []).append(
                {
                    "p_delta_top20": r_delta,
                    "all_gene_pearson": r_all,
                    "mae": mae_val,
                    "mse_top20": mse_top20_val,
                }
            )

        p_delta_top20 = float(np.mean(p_delta_list))
        all_gene_pearson = float(np.mean(all_pearson_list))
        mae = float(np.mean(mae_list))
        mse_top20 = float(np.mean(mse_top20_list))

        subtype_summary = {}
        for subtype, items in sorted(by_subtype_rows.items()):
            subtype_summary[subtype] = {
                "count": len(items),
                "p_delta_top20": float(np.mean([x["p_delta_top20"] for x in items])),
                "all_gene_pearson": float(np.mean([x["all_gene_pearson"] for x in items])),
                "mae": float(np.mean([x["mae"] for x in items])),
                "mse_top20": float(np.mean([x["mse_top20"] for x in items])),
            }

        return ScoreResult(
            correct=bool(p_delta_top20 >= self.threshold),
            score=p_delta_top20,
            expected={"pass_threshold": self.threshold},
            predicted={
                "p_delta_top20": p_delta_top20,
                "all_gene_pearson": all_gene_pearson,
                "mae": mae,
                "mse_top20": mse_top20,
            },
            rationale=(
                f"GEARS Norman evaluation (mode={answer['predictor_mode']}): "
                f"p_delta_top20={p_delta_top20:.4f}, "
                f"all_gene_pearson={all_gene_pearson:.4f}, "
                f"mae={mae:.4f}, mse_top20={mse_top20:.4f}"
            ),
            metadata={
                "p_delta_top20": p_delta_top20,
                "all_gene_pearson": all_gene_pearson,
                "mae": mae,
                "mse_top20": mse_top20,
                "n_perts": len(expected_perts),
                "predictor_mode": answer["predictor_mode"],
                "subtype_metrics": subtype_summary,
                "semantic_contract_id": answer["semantic_contract_id"],
                "predictions_fingerprint": actual_pred_fp,
                "slurm_job_id": str(registry.get("slurm_job_id", "")),
            },
        )
