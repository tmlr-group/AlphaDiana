"""Native AlphaDiana GEARS perturbation benchmark using an enhanced semantic contract."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark

FAST_FINGERPRINT_SAMPLE_BYTES = 65536


def fast_artifact_fingerprint(
    path: Path, sample_bytes: int = FAST_FINGERPRINT_SAMPLE_BYTES
) -> str:
    """Compute a bounded-I/O fingerprint (file size + head/tail 64KB) without full-file hashing."""
    stat = path.stat()
    size = stat.st_size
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


@register_benchmark("gears_perturb")
class GearsPerturbBenchmark(Benchmark):
    """Create public GEARS perturbation tasks without exposing private ground truth."""

    name = "gears_perturb"

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        raw_path = config.get("public_manifest")
        if not raw_path:
            raise ValueError("public_manifest is required")

        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Public manifest not found: {path}")

        manifest = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema") != "gears-perturb-public-v1":
            raise ValueError("Invalid GEARS public manifest schema")

        # Ensure private truth fields are never present in the public manifest
        for forbidden_key in ("true_matrix", "top20_de_idx", "ground_truth_path"):
            if forbidden_key in manifest:
                raise ValueError(
                    f"Public manifest must not contain private ground-truth field '{forbidden_key}'"
                )

        dataset_raw = manifest.get("dataset_name", "norman")
        if not isinstance(dataset_raw, str) or not dataset_raw.strip():
            raise ValueError("dataset_name must be a non-empty string")
        dataset_name = dataset_raw.strip()

        split_raw = manifest.get("split", "simulation")
        if not isinstance(split_raw, str) or not split_raw.strip():
            raise ValueError("split must be a non-empty string")
        split = split_raw.strip()

        seed_raw = manifest.get("seed", 42)
        if isinstance(seed_raw, bool) or not isinstance(seed_raw, int):
            raise ValueError("seed must be an integer")
        seed = int(seed_raw)

        gene_names = manifest.get("gene_names")
        n_genes = manifest.get("n_genes")
        candidates = manifest.get("candidate_perts")
        pert_subtypes = manifest.get("pert_subtypes")

        if (
            not isinstance(gene_names, list)
            or not gene_names
            or any(not isinstance(g, str) or not g for g in gene_names)
        ):
            raise ValueError("gene_names must be a non-empty list of strings")

        if isinstance(n_genes, bool) or not isinstance(n_genes, int) or n_genes != len(gene_names):
            raise ValueError("n_genes does not match gene_names length")

        if (
            not isinstance(candidates, list)
            or not candidates
            or any(not isinstance(p, str) or not p for p in candidates)
            or len(candidates) != len(set(candidates))
        ):
            raise ValueError("candidate_perts must be a non-empty list of unique strings")

        if not isinstance(pert_subtypes, dict):
            raise ValueError("pert_subtypes must be a mapping")
        for pert in candidates:
            subtype_val = pert_subtypes.get(pert)
            if not isinstance(subtype_val, str) or not subtype_val.strip():
                raise ValueError(
                    f"pert_subtypes missing non-empty subtype entry for candidate perturbation '{pert}'"
                )

        ctrl_mean_raw = manifest.get("ctrl_mean")
        if not isinstance(ctrl_mean_raw, list) or len(ctrl_mean_raw) != n_genes:
            raise ValueError(
                "public_manifest must include 'ctrl_mean' statistical anchor of length n_genes"
            )
        ctrl_mean: list[float] = []
        for val in ctrl_mean_raw:
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise ValueError("public_manifest 'ctrl_mean' contains non-finite values")
            ctrl_mean.append(float(val))

        semantic_contract_id = compute_semantic_contract_id(
            dataset_name=dataset_name,
            split=split,
            seed=seed,
            gene_names=gene_names,
            candidate_perts=candidates,
        )
        if (
            "semantic_contract_id" in manifest
            and manifest["semantic_contract_id"] != semantic_contract_id
        ):
            raise ValueError("public_manifest semantic_contract_id does not match coordinate axes")

        task = BenchmarkTask(
            task_id=str(
                config.get(
                    "task_id",
                    f"gears_perturb:{dataset_name}_{split}_seed{seed}",
                )
            ),
            problem=(
                f"Predict post-perturbation gene expression across {n_genes} genes "
                f"for {len(candidates)} perturbations ({dataset_name}, split={split}, seed={seed})."
            ),
            ground_truth=None,
            metadata={
                "public_manifest": str(path),
                "semantic_contract_id": semantic_contract_id,
                "dataset_name": dataset_name,
                "split": split,
                "seed": seed,
                "n_genes": n_genes,
                "gene_names": list(gene_names),
                "candidate_perts": list(candidates),
                "pert_subtypes": {str(k): str(v) for k, v in pert_subtypes.items()},
                "ctrl_mean": ctrl_mean,
            },
        )
        return [task]

    def default_scorer(self) -> str:
        return "gears_perturb"
