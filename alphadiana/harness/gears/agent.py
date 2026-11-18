"""Native AlphaDiana GEARS agent using an enhanced semantic contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent

if TYPE_CHECKING:
    from alphadiana.workflows.config.experiment_config import ExperimentConfig

VALID_PREDICTOR_MODES = ("gears", "cell_mean", "train_mean")
FAST_FINGERPRINT_SAMPLE_BYTES = 65536


def fast_artifact_fingerprint(
    path: Path, sample_bytes: int = FAST_FINGERPRINT_SAMPLE_BYTES
) -> str:
    """Compute a bounded-I/O fingerprint (file size + head/tail 64KB) without full-file hashing."""
    size = path.stat().st_size
    if size <= 0:
        raise ValueError(f"Artifact file is empty: {path}")
    h = hashlib.blake2b(digest_size=16)
    h.update(f"size:{size}:".encode("utf-8"))
    with path.open("rb") as f:
        h.update(f.read(sample_bytes))
        if size > sample_bytes * 2:
            f.seek(size - sample_bytes)
            h.update(f.read(sample_bytes))
    return f"sz{size}_{h.hexdigest()}"


def compute_semantic_contract_id(
    dataset_name: str,
    split: str,
    seed: int,
    gene_names: list[str],
    candidate_perts: list[str],
) -> str:
    """Compute a deterministic semantic contract ID from split metadata and coordinate axes."""
    payload = json.dumps(
        {
            "dataset_name": str(dataset_name),
            "split": str(split),
            "seed": int(seed),
            "n_genes": len(gene_names),
            "gene_names": list(gene_names),
            "n_perts": len(candidate_perts),
            "candidate_perts": list(candidate_perts),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.blake2b(payload, digest_size=16).hexdigest()


def _scalar_str(arr) -> str:
    if hasattr(arr, "item"):
        return str(arr.item())
    return str(arr)


@register_agent("gears")
class GearsAgent(Agent):
    """Verified-replay GEARS adapter supporting gears, cell_mean, and train_mean modes."""

    name = "gears"
    version = "0.1.0"
    owns_task_runtime = True

    @classmethod
    def validate_experiment_config(cls, config: "ExperimentConfig") -> list[str]:
        errors: list[str] = []
        agent_cfg = config.agent_config if isinstance(config.agent_config, dict) else {}
        for key in ("public_manifest", "registry_path", "predictor_mode"):
            val = agent_cfg.get(key)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"agent 'gears' requires non-empty '{key}' in agent.config")

        mode = str(agent_cfg.get("predictor_mode", "") or "").strip()
        if mode and mode not in VALID_PREDICTOR_MODES:
            errors.append(
                f"agent 'gears' predictor_mode must be one of {VALID_PREDICTOR_MODES}; got '{mode}'"
            )

        if config.benchmark_name != "gears_perturb":
            errors.append(
                f"agent 'gears' requires benchmark 'gears_perturb'; got '{config.benchmark_name}'"
            )

        if config.scorer_name != "gears_perturb":
            errors.append(
                f"agent 'gears' requires scorer 'gears_perturb'; got '{config.scorer_name}'"
            )

        scorer_cfg = config.scorer_config if isinstance(config.scorer_config, dict) else {}
        for key in ("private_manifest", "registry_path"):
            val = scorer_cfg.get(key)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"scorer 'gears_perturb' requires non-empty '{key}' in scorer.config")

        return errors

    def setup(self, config: dict) -> None:
        self.config = dict(config)
        for key in (
            "public_manifest",
            "registry_path",
            "predictor_mode",
        ):
            if not config.get(key):
                raise ValueError(f"Missing GEARS agent config: {key}")

        mode = str(config["predictor_mode"]).strip()
        if mode not in VALID_PREDICTOR_MODES:
            raise ValueError(
                f"Unsupported predictor_mode '{mode}'. Expected one of {VALID_PREDICTOR_MODES}"
            )

        self.predictor_mode = mode
        self.manifest_path = Path(config["public_manifest"]).expanduser().resolve()
        self.registry_path = Path(config["registry_path"]).expanduser().resolve()

    def solve(self, task: BenchmarkTask, sandbox=None) -> AgentResponse:
        import numpy as np

        if sandbox is not None:
            raise ValueError("GEARS agent does not use AlphaDiana Sandbox")

        if task.ground_truth is not None:
            raise ValueError("Private truth must not enter Agent tasks")

        if not self.manifest_path.is_file():
            raise FileNotFoundError(f"Public manifest not found: {self.manifest_path}")

        if Path(task.metadata["public_manifest"]).expanduser().resolve() != self.manifest_path:
            raise ValueError("Public manifest path mismatch between task and agent config")

        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        actual_contract_id = compute_semantic_contract_id(
            dataset_name=str(manifest.get("dataset_name", "norman")),
            split=str(manifest.get("split", "simulation")),
            seed=int(manifest.get("seed", 42)),
            gene_names=list(manifest.get("gene_names", [])),
            candidate_perts=list(manifest.get("candidate_perts", [])),
        )
        if actual_contract_id != task.metadata.get("semantic_contract_id"):
            raise ValueError("Semantic contract ID mismatch for public_manifest")

        if not self.registry_path.is_file():
            raise FileNotFoundError(f"Registry file not found: {self.registry_path}")

        registry = json.loads(self.registry_path.read_text(encoding="utf-8"))
        if (
            not isinstance(registry, dict)
            or registry.get("schema") != "gears-perturb-registry-v1"
        ):
            raise ValueError("Invalid GEARS registry schema")

        if registry.get("predictor_mode") != self.predictor_mode:
            raise ValueError(
                f"Registry predictor_mode '{registry.get('predictor_mode')}' "
                f"does not match configured predictor_mode '{self.predictor_mode}'"
            )

        reg_contract_id = registry.get("semantic_contract_id")
        if not isinstance(reg_contract_id, str) or not reg_contract_id.strip():
            raise ValueError("Registry missing required 'semantic_contract_id'")
        if reg_contract_id != actual_contract_id:
            raise ValueError("Registry semantic_contract_id mismatch")

        for split_key in ("dataset_name", "split", "seed"):
            if split_key in registry and str(registry[split_key]) != str(task.metadata[split_key]):
                raise ValueError(f"Registry {split_key} mismatch with task semantic contract")

        pred_raw = registry.get("predictions_path")
        if not isinstance(pred_raw, str) or not pred_raw.strip():
            raise ValueError("Registry missing required 'predictions_path'")
        pred_path = Path(pred_raw).expanduser().resolve()
        if not pred_path.is_file():
            raise FileNotFoundError(f"Predictions file not found: {pred_path}")

        reg_pred_fp = registry.get("predictions_fingerprint")
        if not isinstance(reg_pred_fp, str) or not reg_pred_fp.strip():
            raise ValueError("Registry missing required 'predictions_fingerprint'")

        pred_fingerprint = fast_artifact_fingerprint(pred_path)
        if reg_pred_fp != pred_fingerprint:
            raise ValueError("Predictions fast fingerprint mismatch against registry")

        expected_genes = list(task.metadata["gene_names"])
        expected_perts = list(task.metadata["candidate_perts"])

        with np.load(pred_path, allow_pickle=False) as pred_npz:
            if "predictor_mode" not in pred_npz.files:
                raise ValueError(
                    "Predictions NPZ missing required embedded 'predictor_mode' token"
                )
            embedded_mode = _scalar_str(pred_npz["predictor_mode"])
            if embedded_mode != self.predictor_mode:
                raise ValueError(
                    f"Stale or mismatched predictions NPZ: embedded predictor_mode "
                    f"'{embedded_mode}' != '{self.predictor_mode}'"
                )

            if "semantic_contract_id" not in pred_npz.files:
                raise ValueError(
                    "Predictions NPZ missing required embedded 'semantic_contract_id'"
                )
            embedded_cid = _scalar_str(pred_npz["semantic_contract_id"])
            if embedded_cid != actual_contract_id:
                raise ValueError("Predictions NPZ embedded semantic_contract_id mismatch")

            pred_genes = [str(x) for x in pred_npz["gene_names"].tolist()]
            if "pert_names" in pred_npz.files and "pred_matrix" in pred_npz.files:
                pred_perts = [str(x) for x in pred_npz["pert_names"].tolist()]
                pred_matrix = np.asarray(pred_npz["pred_matrix"], dtype=np.float64)
            else:
                pred_perts = [p for p in expected_perts if p in pred_npz.files]
                if len(pred_perts) != len(expected_perts):
                    raise ValueError("Predictions NPZ missing candidate perturbations")
                pred_matrix = np.vstack(
                    [np.asarray(pred_npz[p], dtype=np.float64) for p in expected_perts]
                )

        if pred_genes != expected_genes:
            raise ValueError("Predictions gene_names order mismatch")

        if pred_perts != expected_perts:
            raise ValueError("Predictions pert_names order mismatch")

        if pred_matrix.shape != (len(expected_perts), len(expected_genes)):
            raise ValueError("Predictions matrix shape mismatch")

        if not np.isfinite(pred_matrix).all():
            raise ValueError("Predictions matrix contains NaN or Inf")

        return AgentResponse(
            answer={
                "predictions_path": str(pred_path),
                "predictions_fingerprint": pred_fingerprint,
                "semantic_contract_id": actual_contract_id,
                "predictor_mode": self.predictor_mode,
            },
            metadata={
                "artifact_count": len(expected_perts),
                "slurm_job_id": str(registry.get("slurm_job_id", "")),
                "predictor_mode": self.predictor_mode,
                "semantic_contract_id": actual_contract_id,
                "predictions_fingerprint": pred_fingerprint,
            },
        )
