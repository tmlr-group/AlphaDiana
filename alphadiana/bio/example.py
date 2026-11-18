"""Run an explicitly constructed PerturbHD comparison without a model or GPU."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import yaml

from alphadiana.bio.score_artifact import (
    BioMethod,
    BioPublicTask,
    CandidateScore,
    CandidateScores,
    TrainExample,
)


def write_json(path: Path, value: object) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    return {
        "path": str(path.resolve()),
        "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def create_fixture(root: Path) -> dict:
    """Construct development inputs; these are not real K562 or protected TEST data."""
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    sha = "sha256:" + hashlib.sha256(b"constructed-bio-fixture-v1").hexdigest()
    candidates = tuple(f"GENE{i:02}" for i in range(20))
    targets = ("CONSTRUCTED_TARGET_A", "CONSTRUCTED_TARGET_B")
    public = BioPublicTask(
        unit_id="constructed-k562-seed1",
        dataset_id="constructed_k562",
        source_revision="constructed-v1",
        official_split=1,
        split_digest=sha,
        task_package_digest=sha,
        cell_context="k562",
        candidate_ids=candidates,
        target_ids=targets,
        train_ids=("TRAIN_A", "TRAIN_B"),
        train_examples=tuple(
            TrainExample(pert=g, pheno=t, mean_diff=v)
            for g, v in (("TRAIN_A", 0.2), ("TRAIN_B", -0.4))
            for t in targets
        ),
        unsupported_candidate_ids=(candidates[-1],),
    )
    positives = {targets[0]: set(candidates[:2]), targets[1]: set(candidates[2:4])}
    labels = {
        "synthetic": True,
        "private_canary": "CONSTRUCTED_LABELS_MUST_STAY_PRIVATE",
        "rows": [
            {"pert": c, "pheno": t, "hit": c in positives[t]}
            for c, t in public.evaluation_index
        ],
    }
    labels_ref = write_json(root / "private/labels.json", labels)
    manifest_ref = write_json(
        root / "manifest.json",
        {
            "schema_version": 1,
            "tasks": [
                {
                    "public": public.model_dump(mode="json"),
                    "evaluator": {
                        "kind": "constructed_fixture",
                        "synthetic": True,
                        "labels": labels_ref,
                    },
                }
            ],
        },
    )
    method = BioMethod(
        kind="state",
        name="constructed_saved_STATE",
        source_revision="constructed-v1",
        checkpoint_sha256=sha,
        model_spec_digest=sha,
        readout_sha256=sha,
        feature_axis_digest=sha,
        control_digest=sha,
        control_label="non-targeting",
        predicted_cells_per_candidate=64,
        control_cells=64,
    )
    captured = CandidateScores(
        task_digest=public.digest,
        candidate_ids=candidates,
        target_ids=targets,
        method=method,
        scores=tuple(
            CandidateScore(
                pert=c, pheno=t, hit_score=1.0 if c in positives[t] else -1.0
            )
            for c, t in public.evaluation_index
        ),
    )
    captured_ref = write_json(
        root / "captured-state.json", captured.model_dump(mode="json")
    )
    gears_method = BioMethod(
        kind="gears",
        name="constructed_saved_GEARS",
        source_revision="constructed-gears-v1",
        checkpoint_sha256=sha,
        feature_axis_digest=sha,
        control_digest=sha,
        control_label="non-targeting",
    )
    captured_gears = CandidateScores(
        task_digest=public.digest,
        candidate_ids=candidates,
        target_ids=targets,
        method=gears_method,
        scores=tuple(
            CandidateScore(
                pert=c, pheno=t, hit_score=0.9 if c in positives[t] else -0.9
            )
            for c, t in public.evaluation_index
        ),
    )
    captured_gears_ref = write_json(
        root / "captured-gears.json", captured_gears.model_dump(mode="json")
    )
    # This prior is invented independently of the evaluator's hit labels.
    gwas_prior_ref = write_json(
        root / "gwas-prior.json",
        {
            "synthetic": True,
            "task_digest": public.digest,
            "source_revision": "constructed-gwas-l2g-v1",
            "trait_by_target": {targets[0]: "SYNTHETIC_TRAIT_A"},
            "evidence": [
                {
                    "locus_id": locus,
                    "trait_id": "SYNTHETIC_TRAIT_A",
                    "candidate_id": candidate,
                    "score": score,
                }
                for locus, candidate, score in (
                    ("SYNTHETIC_LOCUS_1", "GENE04", 0.8),
                    ("SYNTHETIC_LOCUS_2", "GENE04", 0.3),
                    ("SYNTHETIC_LOCUS_2", "GENE00", 0.0),
                )
            ],
        },
    )
    recipes = {}
    for mode in ("train_mean", "gears", "artifact", "gwas_prior"):
        artifact_map = {}
        if mode == "artifact":
            artifact_map = {"artifacts": {public.unit_id: captured_ref}}
        elif mode == "gears":
            artifact_map = {"artifacts": {public.unit_id: captured_gears_ref}}
        elif mode == "gwas_prior":
            artifact_map = {"artifacts": {public.unit_id: gwas_prior_ref}}
        config = {
            "run_id": "bio-" + mode,
            "output_dir": str(root / "results"),
            "max_concurrent": 1,
            "num_samples": 1,
            "task_retries": 0,
            "strict_report": True,
            "agent": {
                "name": "direct_bio",
                "version": "v1",
                "config": {
                    "mode": mode,
                    **artifact_map,
                },
            },
            "benchmark": {"name": "perturbhd", "config": {"manifest": manifest_ref}},
            "scorer": {
                "name": "perturbhd",
                "config": {"allow_constructed_fixtures": True},
            },
        }
        path = root / (mode + ".yaml")
        path.write_text(yaml.safe_dump(config, sort_keys=False))
        recipes[mode] = path
    return {
        "root": root,
        "public": public,
        "manifest": manifest_ref,
        "captured": captured_ref,
        "captured_gears": captured_gears_ref,
        "gwas_prior": gwas_prior_ref,
        "recipes": recipes,
    }


def run_fixture(root: Path):
    import alphadiana as ad

    fixture = create_fixture(root)
    results = {}
    for mode in ("train_mean", "gears", "artifact", "gwas_prior"):
        options = {"mode": mode}
        if mode == "artifact":
            options["artifacts"] = {fixture["public"].unit_id: fixture["captured"]}
        elif mode == "gears":
            options["artifacts"] = {
                fixture["public"].unit_id: fixture["captured_gears"]
            }
        elif mode == "gwas_prior":
            options["artifacts"] = {fixture["public"].unit_id: fixture["gwas_prior"]}
        artifacts = ad.runner(
            output_dir=str(fixture["root"] / "results"),
            run_id="bio-" + mode,
            max_concurrent=1,
            num_samples=1,
            task_retries=0,
            strict_report=True,
        ).compute(
            agent=ad.agent("direct_bio", version="v1", **options),
            data=ad.dataset("perturbhd", manifest=fixture["manifest"]),
            scorer=ad.scorer.create("perturbhd", allow_constructed_fixtures=True),
        )
        results[mode] = str(artifacts.path)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if args.prepare_only:
        print(
            json.dumps(
                {k: str(v) for k, v in create_fixture(args.output)["recipes"].items()}
            )
        )
    else:
        print(json.dumps(run_fixture(args.output)))


if __name__ == "__main__":
    main()
