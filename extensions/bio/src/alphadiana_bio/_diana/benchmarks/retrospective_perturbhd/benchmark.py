"""A scoring unit retains all 50 Hallmarks and the complete live TEST candidate axis."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark

from .inputs import Archive


@register_benchmark("retrospective_perturbhd")
class RetrospectivePerturbHD(Benchmark):
    name = "retrospective_perturbhd"
    requires_serial_execution = True

    @classmethod
    def validate_experiment_config(cls, config):
        errors = super().validate_experiment_config(config)
        if config.scorer_name != cls.name or config.agent_name != "apollo_bio_db_on":
            errors.append(
                "retrospective_perturbhd requires its scorer and apollo_bio_db_on"
            )
        if config.num_samples != 1 or config.task_retries != 0 or config.redo_all:
            errors.append(
                "retrospective DB-on uses one sample, no retries and a fresh run"
            )
        return errors

    def load_tasks(self, config):
        from alphaapollo.domains.bio.db_on.inputs import require

        require(
            set(config) == {"manifest", "sha256", "cells", "splits"},
            "specify manifest, sha256, cells and splits",
        )
        self.archive = Archive(Path(config["manifest"]), config["sha256"])
        cells, splits = config["cells"], config["splits"]
        require(
            isinstance(cells, list)
            and cells
            and len(set(cells)) == len(cells)
            and set(cells) <= self.archive.cells.keys()
            and isinstance(splits, list)
            and splits
            and len(set(splits)) == len(splits)
            and all(type(split) is int and split in (1, 2, 3) for split in splits),
            "invalid retrospective subset",
        )
        return [
            BenchmarkTask(
                task_id=f"{cell}-split-{split}",
                problem=json.dumps(self.archive.public(cell, split)),
                ground_truth=None,
                metadata={
                    "retrospective_manifest": str(self.archive.path),
                    "retrospective_manifest_sha256": config["sha256"],
                },
            )
            for cell in cells
            for split in splits
        ]

    def public_task(self, task):
        return BenchmarkTask(
            task_id=task.task_id, problem=task.problem, ground_truth=None
        )

    def campaign_task_identity(self, tasks):
        return self.archive.manifest

    def default_scorer(self):
        return self.name
