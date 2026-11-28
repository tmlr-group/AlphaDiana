"""Digest-bound public archives for the retrospective, TRAIN-frozen protocol."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

METRIC_SHA = "6a30cb0cb5344de0931c7d20abcdbcf3617c629397baf0d67a0856cb7dd7a433"
COMMON_SHA = "0ad018ffc42679bfff71ab765093cb21c615fecdbc137d790273c5e0e6fc98df"


class Archive:
    def __init__(self, manifest: Path, expected_sha: str):
        from alphaapollo.domains.bio.db_on.inputs import (
            Deployment,
            File,
            FrozenCell,
            require,
            sha,
        )

        self.path = manifest.resolve()
        require(sha(self.path) == expected_sha, "retrospective manifest changed")
        self.manifest = json.loads(self.path.read_text())
        require(
            set(self.manifest)
            == {
                "version",
                "role",
                "deployment",
                "common_axis",
                "metric_source",
                "labels_archive",
            }
            and self.manifest["version"] == 1
            and self.manifest["role"] == "retrospective_previously_evaluated",
            "expected the original retrospective four-cell archive",
        )
        root = self.path.parent
        self.files = {
            name: File.model_validate(self.manifest[name])
            for name in ("deployment", "common_axis", "metric_source", "labels_archive")
        }
        self.deployment = self.files["deployment"].resolve(root)
        config = Deployment.model_validate(yaml.safe_load(self.deployment.read_text()))
        self.cells = {
            name: FrozenCell(name, cell, self.deployment.parent)
            for name, cell in config.cells.items()
        }
        require(
            self.files["common_axis"].sha256 == COMMON_SHA
            and self.files["metric_source"].sha256 == METRIC_SHA,
            "matched axis or official metric differs from the original archive",
        )
        self.common = json.loads(self.files["common_axis"].resolve(root).read_text())
        self.metric_path = self.files["metric_source"].resolve(root)
        # The expensive label archive hash is checked once by scorer setup.
        self.labels = (root / self.files["labels_archive"].path).resolve(strict=True)
        for cell in self.cells.values():
            require(
                cell.config["evaluation"]["archive_sha256"]
                == self.files["labels_archive"].sha256,
                "label archive identity changed",
            )

    def public(self, cell, split):
        item = self.cells[cell]
        public = item.problem(split, item.hallmarks[0])
        public.pop("hallmark")
        return {**public, "hallmarks": item.hallmarks}
