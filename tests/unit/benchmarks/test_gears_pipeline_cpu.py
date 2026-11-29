"""CPU unit tests for the native GEARS perturbation benchmark, agent, and scorer."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from alphadiana.analysis.export import ReportGenerator
from alphadiana.benchmarks.gears_perturb.benchmark import (
    GearsPerturbBenchmark,
    compute_semantic_contract_id,
    fast_artifact_fingerprint,
)
from alphadiana.benchmarks.gears_perturb.scorer import GearsPerturbScorer
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.harness.gears.agent import GearsAgent
from alphadiana.harness.registry import AgentRegistry
from alphadiana.results.artifacts import Artifacts
from alphadiana.scorer.registry import ScorerRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig


def _build_synthetic_fixture(tmp_path: Path) -> dict:
    """Create a 10-gene x 3-perturbation synthetic fixture on CPU."""
    rng = np.random.default_rng(42)
    gene_names = [f"ENSG000000000{i:02d}" for i in range(10)]
    perts = ["FEV", "CBFA2T3", "FEV+CBFA2T3"]
    subtypes = {
        "FEV": "unseen_single",
        "CBFA2T3": "seen_single",
        "FEV+CBFA2T3": "combo_seen1",
    }

    # Control baseline with strong gene-to-gene baseline variation
    ctrl_mean = np.linspace(1.0, 5.0, 10, dtype=np.float64)
    true_deltas = np.array(
        [
            [0.8, -0.6, 0.5, -0.4, 0.3, -0.2, 0.1, -0.1, 0.05, -0.05],
            [-0.7, 0.5, -0.4, 0.6, -0.3, 0.2, -0.15, 0.1, -0.05, 0.05],
            [1.1, -0.9, 0.7, -0.5, 0.4, -0.3, 0.2, -0.2, 0.1, -0.1],
        ],
        dtype=np.float64,
    )
    true_matrix = ctrl_mean[None, :] + true_deltas

    # Top DE indices (all 10 genes sorted by |delta| descending)
    top_de_idx = np.argsort(-np.abs(true_deltas), axis=1).astype(np.int64)

    semantic_contract_id = compute_semantic_contract_id(
        dataset_name="norman",
        split="simulation",
        seed=42,
        gene_names=gene_names,
        candidate_perts=perts,
    )

    public_manifest_path = tmp_path / "public_manifest.json"
    public_manifest = {
        "schema": "gears-perturb-public-v1",
        "dataset_name": "norman",
        "split": "simulation",
        "seed": 42,
        "semantic_contract_id": semantic_contract_id,
        "gene_names": gene_names,
        "n_genes": len(gene_names),
        "candidate_perts": perts,
        "pert_subtypes": subtypes,
        "ctrl_mean": ctrl_mean.tolist(),
    }
    public_manifest_path.write_text(json.dumps(public_manifest, indent=2), encoding="utf-8")

    gt_npz_path = tmp_path / "private_ground_truth.npz"
    np.savez(
        gt_npz_path,
        gene_names=np.array(gene_names),
        pert_names=np.array(perts),
        ctrl_mean=ctrl_mean,
        true_matrix=true_matrix,
        top20_de_idx=top_de_idx,
    )
    gt_fp = fast_artifact_fingerprint(gt_npz_path)

    private_manifest_path = tmp_path / "private_manifest.json"
    private_manifest = {
        "schema": "gears-perturb-private-v1",
        "dataset_name": "norman",
        "split": "simulation",
        "seed": 42,
        "semantic_contract_id": semantic_contract_id,
        "ground_truth_path": str(gt_npz_path),
        "ground_truth_fingerprint": gt_fp,
    }
    private_manifest_path.write_text(json.dumps(private_manifest, indent=2), encoding="utf-8")

    # 1. GEARS predictions (close to true_matrix)
    gears_pred = true_matrix + rng.normal(0.0, 0.03, size=true_matrix.shape)
    # 2. cell_mean predictions (exact control mean for every pert)
    cell_mean_pred = np.tile(ctrl_mean, (len(perts), 1))
    # 3. train_mean predictions (mean of training perturbations)
    train_mean_vec = ctrl_mean + np.array(
        [0.1, -0.05, 0.08, -0.02, 0.04, -0.03, 0.01, -0.01, 0.0, 0.0]
    )
    train_mean_pred = np.tile(train_mean_vec, (len(perts), 1))

    modes = {
        "gears": gears_pred,
        "cell_mean": cell_mean_pred,
        "train_mean": train_mean_pred,
    }

    registries = {}
    for mode, matrix in modes.items():
        pred_path = tmp_path / f"predictions_{mode}.npz"
        np.savez(
            pred_path,
            predictor_mode=np.array(mode),
            semantic_contract_id=np.array(semantic_contract_id),
            gene_names=np.array(gene_names),
            pert_names=np.array(perts),
            pred_matrix=matrix,
            **{p: matrix[idx] for idx, p in enumerate(perts)},
        )
        pred_fp = fast_artifact_fingerprint(pred_path)
        reg_path = tmp_path / f"registry_{mode}.json"
        reg_data = {
            "schema": "gears-perturb-registry-v1",
            "run_id": f"gears_norman_seed42_{mode}",
            "dataset_name": "norman",
            "split": "simulation",
            "seed": 42,
            "predictor_mode": mode,
            "semantic_contract_id": semantic_contract_id,
            "predictions_path": str(pred_path),
            "predictions_fingerprint": pred_fp,
            "slurm_job_id": "300001",
        }
        reg_path.write_text(json.dumps(reg_data, indent=2), encoding="utf-8")
        registries[mode] = {
            "registry_path": str(reg_path),
            "predictions_path": str(pred_path),
            "predictions_fingerprint": pred_fp,
        }

    return {
        "public_manifest": str(public_manifest_path),
        "private_manifest": str(private_manifest_path),
        "gt_npz": str(gt_npz_path),
        "semantic_contract_id": semantic_contract_id,
        "registries": registries,
    }


def test_component_registration():
    assert BenchmarkRegistry.get("gears_perturb") is GearsPerturbBenchmark
    assert AgentRegistry.get("gears") is GearsAgent
    assert ScorerRegistry.get("gears_perturb") is GearsPerturbScorer
    code = """
from alphadiana.workflows.setup.components import (
    AgentRegistry, BenchmarkRegistry, ScorerRegistry, register_builtin_components,
)
register_builtin_components()
assert BenchmarkRegistry.get("gears_perturb").__module__ == "alphadiana.benchmarks.gears_perturb.benchmark"
assert AgentRegistry.get("gears").__module__ == "alphadiana.harness.gears.agent"
assert ScorerRegistry.get("gears_perturb").__module__ == "alphadiana.benchmarks.gears_perturb.scorer"
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=20)


def test_gears_end_to_end_and_cell_mean_zero_delta(tmp_path: Path):
    fx = _build_synthetic_fixture(tmp_path)

    benchmark = GearsPerturbBenchmark()
    tasks = benchmark.load_tasks({"public_manifest": fx["public_manifest"]})
    assert len(tasks) == 1
    task = benchmark.public_task(tasks[0])
    assert task.ground_truth is None
    assert task.metadata["n_genes"] == 10
    assert len(task.metadata["candidate_perts"]) == 3
    assert task.metadata["semantic_contract_id"] == fx["semantic_contract_id"]

    results = {}
    for mode in ("gears", "cell_mean", "train_mean"):
        reg_info = fx["registries"][mode]
        agent = GearsAgent()
        agent.setup(
            {
                "public_manifest": fx["public_manifest"],
                "registry_path": reg_info["registry_path"],
                "predictor_mode": mode,
            }
        )
        response = agent.solve(task)
        assert response.answer["predictor_mode"] == mode
        assert response.answer["semantic_contract_id"] == fx["semantic_contract_id"]
        assert response.metadata["artifact_count"] == 3

        scorer = GearsPerturbScorer()
        scorer.setup(
            {
                "private_manifest": fx["private_manifest"],
                "registry_path": reg_info["registry_path"],
                "pass_threshold": 0.0,
            }
        )
        score_res = scorer.score(task, response)
        results[mode] = score_res

    # Verify cell_mean has exact 0.0 p_delta_top20 while high all_gene_pearson
    assert results["cell_mean"].score == 0.0
    assert results["cell_mean"].metadata["p_delta_top20"] == 0.0
    assert results["cell_mean"].metadata["all_gene_pearson"] > 0.90

    # Verify GEARS strongly outperforms both baselines on p_delta_top20 and mse_top20
    assert results["gears"].score > 0.95
    assert results["gears"].score > results["train_mean"].score
    assert results["gears"].metadata["mse_top20"] < results["cell_mean"].metadata["mse_top20"]
    assert "unseen_single" in results["gears"].metadata["subtype_metrics"]
    assert "combo_seen1" in results["gears"].metadata["subtype_metrics"]


def test_enhanced_semantic_contract_guards(tmp_path: Path):
    fx = _build_synthetic_fixture(tmp_path)
    reg_info = fx["registries"]["gears"]

    benchmark = GearsPerturbBenchmark()
    task = benchmark.load_tasks({"public_manifest": fx["public_manifest"]})[0]

    agent = GearsAgent()
    agent.setup(
        {
            "public_manifest": fx["public_manifest"],
            "registry_path": reg_info["registry_path"],
            "predictor_mode": "gears",
        }
    )

    # 1. Private truth leak into task must be blocked by Agent and Scorer
    task.ground_truth = {"leaked": True}
    with pytest.raises(ValueError, match="Private truth must not enter Agent tasks"):
        agent.solve(task)
    task.ground_truth = None

    response = agent.solve(task)

    # 2. Stale / cross-mode artifact mix-up (e.g. cell_mean NPZ pointed to by gears registry)
    stale_reg_path = tmp_path / "registry_stale.json"
    stale_reg_data = json.loads(Path(reg_info["registry_path"]).read_text(encoding="utf-8"))
    stale_reg_data["predictions_path"] = fx["registries"]["cell_mean"]["predictions_path"]
    stale_reg_data["predictions_fingerprint"] = fx["registries"]["cell_mean"][
        "predictions_fingerprint"
    ]
    stale_reg_path.write_text(json.dumps(stale_reg_data, indent=2), encoding="utf-8")

    with pytest.raises(ValueError, match="embedded predictor_mode"):
        stale_agent = GearsAgent()
        stale_agent.setup(
            {
                "public_manifest": fx["public_manifest"],
                "registry_path": str(stale_reg_path),
                "predictor_mode": "gears",
            }
        )
        stale_agent.solve(task)

    # 3. Statistical anchor (ctrl_mean) drift between public manifest and private truth
    scorer = GearsPerturbScorer()
    scorer.setup(
        {
            "private_manifest": fx["private_manifest"],
            "registry_path": reg_info["registry_path"],
        }
    )
    drifted_task = benchmark.load_tasks({"public_manifest": fx["public_manifest"]})[0]
    drifted_task.metadata["ctrl_mean"] = [x + 0.5 for x in drifted_task.metadata["ctrl_mean"]]
    with pytest.raises(ValueError, match="statistical anchor mismatch"):
        scorer.score(drifted_task, response)

    # 4. Predictions file corruption after Agent solve is caught by fast bounded-I/O fingerprint
    pred_file = Path(reg_info["predictions_path"])
    original_bytes = pred_file.read_bytes()
    try:
        pred_file.write_bytes(original_bytes + b"corrupt")
        with pytest.raises(ValueError, match="fast fingerprint mismatch"):
            scorer.score(task, response)
    finally:
        pred_file.write_bytes(original_bytes)

    # 5. Missing required semantic_contract_id in registry or missing subtype in manifest must fail fast
    incomplete_reg_path = tmp_path / "registry_incomplete.json"
    incomplete_reg = json.loads(Path(reg_info["registry_path"]).read_text(encoding="utf-8"))
    incomplete_reg.pop("semantic_contract_id", None)
    incomplete_reg_path.write_text(json.dumps(incomplete_reg, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="missing required 'semantic_contract_id'"):
        inc_agent = GearsAgent()
        inc_agent.setup(
            {
                "public_manifest": fx["public_manifest"],
                "registry_path": str(incomplete_reg_path),
                "predictor_mode": "gears",
            }
        )
        inc_agent.solve(task)

    bad_manifest_path = tmp_path / "bad_public_manifest.json"
    bad_manifest = json.loads(Path(fx["public_manifest"]).read_text(encoding="utf-8"))
    bad_manifest["pert_subtypes"].pop("FEV", None)
    bad_manifest_path.write_text(json.dumps(bad_manifest, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="pert_subtypes missing non-empty subtype"):
        benchmark.load_tasks({"public_manifest": str(bad_manifest_path)})


def test_result_store_and_artifacts_gears_cpu(tmp_path: Path):
    fx = _build_synthetic_fixture(tmp_path)
    reg_info = fx["registries"]["gears"]

    benchmark = GearsPerturbBenchmark()
    task = benchmark.load_tasks(
        {
            "public_manifest": fx["public_manifest"],
            "task_id": "gears_perturb:norman_seed42_unit",
        }
    )[0]

    agent = GearsAgent()
    agent.setup(
        {
            "public_manifest": fx["public_manifest"],
            "registry_path": reg_info["registry_path"],
            "predictor_mode": "gears",
        }
    )
    response = agent.solve(task)

    scorer = GearsPerturbScorer()
    scorer.setup(
        {
            "private_manifest": fx["private_manifest"],
            "registry_path": reg_info["registry_path"],
            "pass_threshold": 0.5,
        }
    )
    score_res = scorer.score(task, response)

    results_dir = tmp_path / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = results_dir / "gears_cpu_unit_test.jsonl"
    record = {
        "task_id": task.task_id,
        "sample_index": 0,
        "run_id": "gears_cpu_unit_test",
        "problem": task.problem,
        "ground_truth": task.ground_truth,
        "expected": score_res.expected,
        "predicted": score_res.predicted,
        "score": score_res.score,
        "correct": score_res.correct,
        "score_status": "valid_scored",
        "metadata": score_res.metadata,
    }
    jsonl_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    artifacts = Artifacts(jsonl_path)
    rows = artifacts.records()
    assert len(rows) == 1
    assert rows[0]["score_status"] == "valid_scored"
    assert rows[0]["score"] > 0.95
    summary = ReportGenerator().generate(artifacts.store)
    assert summary.completed == 1


def test_config_validator_gears(tmp_path: Path):
    fx = _build_synthetic_fixture(tmp_path)
    reg_info = fx["registries"]["gears"]
    valid_cfg = {
        "run_id": "gears_validate_test",
        "output_dir": str(tmp_path / "results"),
        "max_concurrent": 1,
        "num_samples": 1,
        "task_retries": 0,
        "agent": {
            "name": "gears",
            "version": "0.1.0",
            "config": {
                "public_manifest": fx["public_manifest"],
                "registry_path": reg_info["registry_path"],
                "predictor_mode": "gears",
            },
        },
        "benchmark": {
            "name": "gears_perturb",
            "config": {
                "public_manifest": fx["public_manifest"],
            },
        },
        "scorer": {
            "name": "gears_perturb",
            "config": {
                "private_manifest": fx["private_manifest"],
                "registry_path": reg_info["registry_path"],
            },
        },
    }
    valid_yaml = tmp_path / "valid.yaml"
    valid_yaml.write_text(yaml.safe_dump(valid_cfg, sort_keys=False), encoding="utf-8")
    exp_ok = ExperimentConfig.from_yaml(str(valid_yaml))
    assert GearsAgent.validate_experiment_config(exp_ok) == []

    invalid_cfg = dict(valid_cfg)
    invalid_cfg["agent"] = {
        "name": "gears",
        "version": "0.1.0",
        "config": {
            "public_manifest": fx["public_manifest"],
            "registry_path": reg_info["registry_path"],
            "predictor_mode": "invalid_mode",
        },
    }
    invalid_yaml = tmp_path / "invalid.yaml"
    invalid_yaml.write_text(yaml.safe_dump(invalid_cfg, sort_keys=False), encoding="utf-8")
    exp_bad = ExperimentConfig.from_yaml(str(invalid_yaml))
    errors = GearsAgent.validate_experiment_config(exp_bad)
    assert any("predictor_mode" in err for err in errors)


def test_perturbhd_direct_bio_gears_comparison_and_bundle_projection(tmp_path: Path):
    from alphadiana.benchmarks.bio.score_artifact import CandidateScores
    from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
    from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
    from alphadiana.harness.direct_bio.agent import DirectBioAgent
    from alphadiana.workflows.bio_example import create_fixture, write_json

    fixture = create_fixture(tmp_path / "perturbhd_fx")
    phd_bm = PerturbHDBenchmark()
    priv_task = phd_bm.load_tasks({"manifest": fixture["manifest"]})[0]
    pub_task = phd_bm.public_task(priv_task)

    phd_scorer = PerturbHDScorer()
    phd_scorer.setup({"allow_constructed_fixtures": True})

    # 1. Compare direct_bio train_mean vs direct_bio gears (saved CandidateScores)
    tm_agent = DirectBioAgent()
    tm_agent.setup({"mode": "train_mean"})
    tm_resp = tm_agent.solve(pub_task)
    tm_score = phd_scorer.score(priv_task, tm_resp)

    gears_agent = DirectBioAgent()
    gears_agent.setup(
        {
            "mode": "gears",
            "artifacts": {fixture["public"].unit_id: fixture["captured_gears"]},
        }
    )
    gears_resp = gears_agent.solve(pub_task)
    gears_score = phd_scorer.score(priv_task, gears_resp)

    gears_artifact = CandidateScores.model_validate_json(gears_resp.answer)
    assert gears_artifact.method.kind == "gears"
    assert gears_resp.metadata["execution_mode"] == "offline_gears"
    assert gears_score.score > tm_score.score
    assert gears_score.score == 0.5
    assert gears_score.metadata["metrics"]["recall_at_fdr"] == 1.0

    # 2. Project a raw GEARS predictions.npz bundle through direct_bio mode='gears'
    candidates = list(fixture["public"].candidate_ids)
    targets = list(fixture["public"].target_ids)
    ctrl_mean = np.zeros(len(targets), dtype=np.float64)
    pred_matrix = np.full((len(candidates), len(targets)), -1.0, dtype=np.float64)
    # Mark true positives (GENE00, GENE01 for TARGET_A; GENE02, GENE03 for TARGET_B)
    pred_matrix[0, 0] = 2.0
    pred_matrix[1, 0] = 1.8
    pred_matrix[2, 1] = 2.1
    pred_matrix[3, 1] = 1.9

    npz_path = fixture["root"] / "gears_predictions.npz"
    np.savez(
        npz_path,
        predictor_mode=np.array("gears"),
        gene_names=np.array(targets),
        pert_names=np.array(candidates),
        ctrl_mean=ctrl_mean,
        pred_matrix=pred_matrix,
    )
    from alphacore.hashing import file_sha256

    npz_digest = f"sha256:{file_sha256(npz_path)}"
    bundle_ref = write_json(
        fixture["root"] / "gears_bundle.json",
        {
            "schema": "gears-bio-lock-v1",
            "method_name": "gears_norman_projected",
            "predictions_path": "gears_predictions.npz",
            "predictions_sha256": npz_digest,
            "score_mode": "signed_delta",
            "control_label": "ctrl",
        },
    )
    proj_agent = DirectBioAgent()
    proj_agent.setup(
        {
            "mode": "gears",
            "artifacts": {fixture["public"].unit_id: bundle_ref},
        }
    )
    proj_resp = proj_agent.solve(pub_task)
    proj_score = phd_scorer.score(priv_task, proj_resp)
    assert proj_score.score == 0.5
    assert proj_score.metadata["metrics"]["recall_at_fdr"] == 1.0

    # 3. Reject non-gears artifact when mode='gears'
    bad_agent = DirectBioAgent()
    bad_agent.setup(
        {
            "mode": "gears",
            "artifacts": {fixture["public"].unit_id: fixture["captured"]},
        }
    )
    with pytest.raises(ValueError, match="requires method.kind 'gears'"):
        bad_agent.solve(pub_task)

    # 4. Reject escaping predictions_path and tampered predictions.npz ([P1])
    escape_ref = write_json(
        fixture["root"] / "gears_escape.json",
        {
            "schema": "gears-bio-lock-v1",
            "predictions_path": "../outside.npz",
            "predictions_sha256": npz_digest,
        },
    )
    esc_agent = DirectBioAgent()
    esc_agent.setup(
        {
            "mode": "gears",
            "artifacts": {fixture["public"].unit_id: escape_ref},
        }
    )
    with pytest.raises(ValueError, match="escapes its bundle directory"):
        esc_agent.solve(pub_task)

    for link_path in ("linked.npz", "linked_directory/gears_predictions.npz"):
        (fixture["root"] / "linked.npz").symlink_to(npz_path)
        (fixture["root"] / "linked_directory").symlink_to(
            fixture["root"], target_is_directory=True
        )
        link_ref = write_json(
            fixture["root"] / "gears_link.json",
            {
                "schema": "gears-bio-lock-v1",
                "predictions_path": link_path,
                "predictions_sha256": npz_digest,
            },
        )
        esc_agent.setup(
            {"mode": "gears", "artifacts": {fixture["public"].unit_id: link_ref}}
        )
        with pytest.raises(ValueError, match="may not contain symlinks"):
            esc_agent.solve(pub_task)
        (fixture["root"] / "linked.npz").unlink()
        (fixture["root"] / "linked_directory").unlink()

    # An updated archive with the same shape and byte count needs a new lock.
    size = npz_path.stat().st_size
    pred_matrix[0, 0] = 3.0
    np.savez(
        npz_path,
        predictor_mode=np.array("gears"),
        gene_names=np.array(targets),
        pert_names=np.array(candidates),
        ctrl_mean=ctrl_mean,
        pred_matrix=pred_matrix,
    )
    assert npz_path.stat().st_size == size
    with pytest.raises(ValueError, match="predictions_sha256 mismatch"):
        proj_agent.solve(pub_task)

    # 5. Malformed predictions_sha256 must return a static error without echoing input
    canary = "PRIVATE_GEARS_FINGERPRINT_CANARY"
    bad_fp_ref = write_json(
        fixture["root"] / "gears_bad_fp.json",
        {
            "schema": "gears-bio-lock-v1",
            "predictions_path": "gears_predictions.npz",
            "predictions_sha256": canary,
        },
    )
    bad_fp_agent = DirectBioAgent()
    bad_fp_agent.setup(
        {
            "mode": "gears",
            "artifacts": {fixture["public"].unit_id: bad_fp_ref},
        }
    )
    with pytest.raises(ValueError, match="invalid GEARS predictions_sha256") as err:
        bad_fp_agent.solve(pub_task)
    assert canary not in str(err.value)
