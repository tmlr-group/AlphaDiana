"""Run the digest-bound original metrics only after all 50 live episodes are sealed."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
from zipfile import ZipFile

from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer

from .inputs import Archive


@register_scorer("retrospective_perturbhd")
class RetrospectiveScorer(Scorer):
    name = "retrospective_perturbhd"

    def score_contract(self):
        return {
            "schema_version": 1,
            "kind": "continuous",
            "primary_metric": "recall_at_budget",
        }

    def setup(self, config):
        from alphaapollo.domains.bio.db_on.inputs import require

        require(
            not config,
            "retrospective scorer configuration comes from the task manifest",
        )
        self.archives = {}
        self.labels = {}

    def _archive(self, task):
        key = (
            task.metadata["retrospective_manifest"],
            task.metadata["retrospective_manifest_sha256"],
        )
        if key not in self.archives:
            archive = Archive(Path(key[0]), key[1])
            archive.files["labels_archive"].resolve(archive.path.parent)
            self.archives[key] = archive
        return self.archives[key]

    def _labels(self, task):
        import pandas as pd
        from alphaapollo.domains.bio.db_on.inputs import require

        archive = self._archive(task)
        public = json.loads(task.problem)
        cell, split = public["cell_line"], public["official_split"]
        key = (str(archive.path), cell, split)
        if key in self.labels:
            return self.labels[key]
        frozen = archive.cells[cell]
        require(
            public == archive.public(cell, split), "retrospective public task changed"
        )
        cfg = frozen.config
        member = (
            f"analysis_data/mean_effects_aucell/{cfg['dataset']['id']}"
            f"-h.all-{cfg['dataset'].get('technical_split', 'all')}.pq"
        )
        with ZipFile(archive.labels) as zipped:
            raw = zipped.read(member)
        require(
            hashlib.sha256(raw).hexdigest() == cfg["evaluation"]["effects_sha256"],
            "official measured effects changed",
        )
        spec = importlib.util.spec_from_file_location(
            "_retrospective_hit_discovery", archive.metric_path
        )
        metric = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(metric)
        effects = pd.read_parquet(io.BytesIO(raw))
        keys = ["pert", "pheno"]
        full = effects.loc[effects[f"split-{split}"] == "test", keys + ["mean_diff"]]
        require(
            set(full["pert"]) == set(public["candidate_ids"])
            and set(full["pheno"]) == set(public["hallmarks"])
            and not full.duplicated(keys).any()
            and len(full) == len(public["candidate_ids"]) * 50,
            "official TEST label axis changed",
        )
        # Hits are inherited from the FULL TEST axis before matched-axis restriction.
        labels = metric.insert_rank_hits(full.rename(columns={"mean_diff": "effect"}))[
            keys + ["hit"]
        ]
        common = archive.common[cell][str(split)]["common_candidate_ids"]
        labels = labels.loc[labels["pert"].isin(common)].astype(
            dict.fromkeys(keys, str)
        )
        labels = labels.sort_values(keys)
        require(
            set(common) <= set(public["candidate_ids"])
            and len(labels) == len(common) * 50
            and labels.groupby("pheno")["hit"].any().all(),
            "invalid original matched scoring axis",
        )
        self.labels[key] = (archive, metric, labels)
        return self.labels[key]

    def validate_task(self, task):
        self._labels(task)

    def score(self, task, response):
        import numpy as np
        import pandas as pd
        from alphaapollo.domains.bio.db_on.evidence import read_unit
        from alphaapollo.domains.bio.db_on.inputs import require

        archive, metric, labels = self._labels(task)
        public, values = read_unit(
            archive.cells, archive.files["deployment"].sha256, response.answer
        )
        require(
            public == json.loads(task.problem), "prediction belongs to another unit"
        )
        pred = pd.DataFrame(
            {
                "pert": np.repeat(public["candidate_ids"], 50),
                "pheno": np.tile(public["hallmarks"], len(public["candidate_ids"])),
                "hit_score": values.ravel(),
            }
        )
        pred = pred.loc[pred["pert"].isin(labels["pert"])].sort_values(
            ["pert", "pheno"]
        )
        np.testing.assert_array_equal(
            pred[["pert", "pheno"]].to_numpy(), labels[["pert", "pheno"]].to_numpy()
        )
        # One shared Monte Carlo RNG across all 50 Hallmarks, exactly as in the archive.
        budget = metric.evaluate_hit_prioritization(pred, labels, [0.05])
        fdr = metric.evaluate_hit_simulation(
            pred, labels, [0.20], tie_n_mc_samples=100, seed=0
        )
        require(
            len(budget) == len(fdr) == 50
            and np.isfinite(budget["recall"]).all()
            and np.isfinite(fdr["recall"]).all(),
            "incomplete official metrics",
        )
        return ScoreResult(
            correct=None,
            score=float(budget["recall"].mean()),
            expected=None,
            predicted=response.answer,
            metadata={
                "role": "retrospective_previously_evaluated",
                "metric_source_sha256": archive.files["metric_source"].sha256,
                "common_axis_sha256": archive.files["common_axis"].sha256,
                "recall_at_fdr": float(fdr["recall"].mean()),
                "budget_by_hallmark": budget.to_dict(orient="records"),
                "fdr_by_hallmark": json.loads(fdr.to_json(orient="records")),
            },
        )
