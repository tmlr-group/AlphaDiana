"""Run an explicitly constructed PerturbHD comparison without a model or GPU."""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from pathlib import Path

import yaml

from alphadiana.benchmarks.bio.score_artifact import (
    BioMethod,
    BioPublicTask,
    CandidateScore,
    CandidateScores,
    TrainExample,
)
from alphadiana.harness.direct_bio.celloracle_artifact import fit_celloracle_readout


def write_json(path: Path, value: object) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()
    reference = path.with_name(path.stem + ".approved-" + uuid.uuid4().hex + ".json")
    reference.write_bytes(payload)
    reference.chmod(0o400)
    path.write_bytes(payload)
    return {
        "path": str(path.resolve()),
        "sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
        "reference_path": str(reference.resolve()),
    }


def bundle_reference(binding: dict) -> dict:
    """Express a generated file and its approval relative to their bundle."""
    return {
        **binding,
        "path": Path(binding["path"]).name,
        "reference_path": Path(binding["reference_path"]).name,
    }


def create_fixture(root: Path, *, full_candidate_coverage: bool = False) -> dict:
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
        unsupported_candidate_ids=() if full_candidate_coverage else (candidates[-1],),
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
    co_root = root / "celloracle"
    regulators = [*candidates, "TRAIN_A", "TRAIN_B"]
    co_features = [*regulators, "READOUT_A", "READOUT_B"]
    regulators_by_target = {"READOUT_A": regulators, "READOUT_B": regulators}
    cells = [
        [1.0 + 0.1 * ((i + row) % 5) for i in range(len(co_features))]
        for row in range(6)
    ]
    base_grn_ref = write_json(
        co_root / "base_grn.json",
        {
            "schema_version": 1,
            "source_revision": "constructed-celloracle-grn-v1",
            "regulators_by_target": regulators_by_target,
        },
    )
    control_ref = write_json(
        co_root / "control.json",
        {
            "schema_version": 1,
            "cell_context": "k562",
            "control_label": "non-targeting",
            "feature_ids": co_features,
            "cells": cells,
        },
    )
    readout = fit_celloracle_readout(
        public,
        feature_ids=co_features,
        control_cells=cells,
        regulators_by_target=regulators_by_target,
    )
    readout_ref = write_json(co_root / "readout.json", readout.model_dump(mode="json"))
    celloracle_ref = write_json(
        co_root / "spec.json",
        {
            "schema_version": 1,
            "unit_id": public.unit_id,
            "task_package_digest": public.task_package_digest,
            "split_digest": public.split_digest,
            "cell_context": "k562",
            "source_revision": "constructed-celloracle-v1",
            "feature_ids": co_features,
            "control_label": "non-targeting",
            "base_grn": bundle_reference(base_grn_ref),
            "control": bundle_reference(control_ref),
            "readout": bundle_reference(readout_ref),
        },
    )
    artifact_by_mode = {
        "gears": captured_gears_ref,
        "artifact": captured_ref,
        "gwas_prior": gwas_prior_ref,
    }
    if full_candidate_coverage:
        artifact_by_mode["celloracle"] = celloracle_ref
    recipes = {}
    for mode in ("train_mean", *artifact_by_mode):
        artifact_map = (
            {"artifacts": {public.unit_id: artifact_by_mode[mode]}}
            if mode in artifact_by_mode
            else {}
        )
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
        "celloracle": celloracle_ref,
        "gwas_prior": gwas_prior_ref,
        "recipes": recipes,
    }


def run_fixture(root: Path):
    import alphadiana as ad

    fixture = create_fixture(root, full_candidate_coverage=True)
    artifact_by_mode = {
        "artifact": fixture["captured"],
        "gears": fixture["captured_gears"],
        "celloracle": fixture["celloracle"],
        "gwas_prior": fixture["gwas_prior"],
    }
    results = {}
    for mode in ("train_mean", *artifact_by_mode):
        options = {"mode": mode}
        if mode in artifact_by_mode:
            options["artifacts"] = {fixture["public"].unit_id: artifact_by_mode[mode]}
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


def write_apollo_recipe(root: Path, solver_config: Path) -> Path:
    """Prepare the Apollo route: an MCP-granted constructed task and its run recipe."""
    from alphadiana.testing.bio_pi_fixture import (
        APOLLO_METHOD,
        apollo_run_config,
    )
    from alphadiana.testing.bio_pi_fixture import create_fixture as create_tool_fixture

    root = Path(root).resolve()
    fixture = create_tool_fixture(root / "apollo-task", agent_method=APOLLO_METHOD)
    config = apollo_run_config(
        fixture,
        solver_config=solver_config,
        output_root=root / "apollo-solver",
        run_id="bio-apollo",
    )
    path = root / "apollo.yaml"
    path.write_text(yaml.safe_dump(config, sort_keys=False))
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument(
        "--apollo-solver-config",
        type=Path,
        help="also write apollo.yaml: one tool-granted task for Apollo's Bio solver recipe",
    )
    args = parser.parse_args()
    if args.apollo_solver_config is not None and not args.prepare_only:
        parser.error("--apollo-solver-config requires --prepare-only")
    if args.prepare_only:
        recipes = {
            name: str(path)
            for name, path in create_fixture(
                args.output, full_candidate_coverage=True
            )["recipes"].items()
        }
        if args.apollo_solver_config is not None:
            recipes["apollo"] = str(
                write_apollo_recipe(args.output, args.apollo_solver_config)
            )
        print(json.dumps(recipes))
        return
    print(json.dumps(run_fixture(args.output)))


if __name__ == "__main__":
    main()
