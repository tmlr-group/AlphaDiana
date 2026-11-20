"""Direct methods over the same public task and candidate-score contract."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent


@register_agent("direct_bio")
class DirectBioAgent(Agent):
    name = "direct_bio"
    version = "v1"

    @classmethod
    def validate_experiment_config(cls, config):
        try:
            agent = cls()
            agent.setup(config.agent_config)
            previous = Path(config.output_dir) / config.run_id / "run_manifest.json"
            if (
                previous.is_file()
                and json.loads(previous.read_text()).get("agent_identity")
                != agent.execution_identity()
            ):
                return [
                    "direct_bio method or artifact binding changed; use a new run_id"
                ]
        except (ValueError, OSError) as exc:
            return [str(exc)]
        return []

    def execution_identity(self):
        identity = {
            "schema": "alphadiana.direct-bio-settings.v2",
            "mode": self.mode,
            "artifacts": [
                {"task_id": key, "reference": ref.model_dump(mode="json")}
                for key, ref in sorted(self.artifacts.items())
            ],
        }
        if self.mode == "artifact":
            inputs = []
            for key, scores in sorted(self._captured_artifact_values().items()):
                content = (
                    json.dumps(
                        scores.model_dump(mode="json"),
                        sort_keys=True,
                        allow_nan=False,
                        separators=(",", ":"),
                    )
                    if scores is not None
                    else None
                )
                inputs.append({"task_id": key, "content": content})
            identity["inputs"] = inputs
        return identity

    def _captured_artifact_values(self):
        """Identity and solve share the same admitted objects for this setup."""
        from alphadiana.benchmarks.bio.score_artifact import CandidateScores

        if self._captured_artifacts is None:
            self._captured_artifacts = {}
            for key, ref in self.artifacts.items():
                try:
                    value = CandidateScores.model_validate_json(ref.read(Path.cwd()))
                except (ValueError, TypeError, OSError):
                    value = None
                self._captured_artifacts[key] = value
        return self._captured_artifacts

    def validate_resume(self, manifest, *, has_results):
        if has_results and self.mode in {"apollo_run", "gears", "gwas_prior"}:
            raise ValueError(
                "saved Bio content references require a new run_id before reusing saved scores"
            )

    def setup(self, config):
        from alphadiana.benchmarks.bio.score_artifact import BoundFile
        from alphadiana.data_preprocess.bio.state_readout_precheck import EvidenceFile

        self._captured_artifacts = None
        self.mode = config.get("mode", "train_mean")
        if self.mode not in {
            "train_mean",
            "gears",
            "artifact",
            "apollo_run",
            "celloracle",
            "gwas_prior",
        } or set(config) - {
            "mode",
            "artifacts",
        }:
            raise ValueError(
                "direct_bio requires mode train_mean, gears, artifact, apollo_run, celloracle or gwas_prior"
            )
        raw = config.get("artifacts", {})
        if (
            not isinstance(raw, dict)
            or (self.mode != "train_mean" and not raw)
            or (self.mode == "train_mean" and raw)
        ):
            raise ValueError(
                "saved-score modes require nonempty task-bound artifact references"
            )
        try:
            reader = EvidenceFile if self.mode == "apollo_run" else BoundFile
            self.artifacts = {
                k: reader.model_validate_json(json.dumps(v)) for k, v in raw.items()
            }
        except (ValueError, TypeError):
            raise ValueError(
                "saved-artifact bindings require an approved reference_path for content admission"
            ) from None

    def solve(self, task, sandbox=None):
        from alphadiana.benchmarks.bio.score_artifact import (
            BioPublicTask,
            train_mean_scores,
        )

        if sandbox is not None:
            raise ValueError("offline direct_bio methods do not use a sandbox")
        public = BioPublicTask.model_validate_json(
            json.dumps(json.loads(task.problem)["task"])
        )
        if self.mode == "train_mean":
            scores = train_mean_scores(public)
        elif self.mode == "gears":
            from alphadiana.harness.direct_bio.gears_artifact import (
                load_gears_candidate_scores,
            )

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no saved GEARS artifact for this Bio task")
            scores = load_gears_candidate_scores(public, ref, Path.cwd())
        elif self.mode == "apollo_run":
            from alphadiana.integrations.apollo.bio_artifact import import_apollo_run

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no locked Apollo run for this Bio task")
            scores = import_apollo_run(public, ref, Path.cwd())
        elif self.mode == "gwas_prior":
            from alphadiana.harness.direct_bio.gwas_prior import gwas_prior_scores

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no bound synthetic GWAS prior for this Bio task")
            scores = gwas_prior_scores(public, ref, Path.cwd())
        elif self.mode == "celloracle":
            from alphadiana.harness.direct_bio.celloracle_artifact import (
                celloracle_scores,
            )

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no bound CellOracle specification for this Bio task")
            scores = celloracle_scores(public, ref, Path.cwd())
        else:
            if task.task_id not in self.artifacts:
                raise ValueError("no saved score artifact for this Bio task")
            scores = self._captured_artifact_values()[task.task_id]
            if scores is None:
                raise ValueError("invalid saved candidate-score artifact")
            if scores.method.kind == "celloracle":
                raise ValueError(
                    "direct_bio mode 'artifact' does not accept 'celloracle'; use its dedicated mode"
                )
            if scores.method.kind == "gwas_prior":
                raise ValueError("saved GWAS prior evidence requires mode gwas_prior")
        scores.submission(public)
        text = scores.model_dump_json()
        return AgentResponse(
            answer=text,
            raw_output=text,
            metadata={
                "method": scores.method.model_dump(
                    mode="json", exclude={"precheck_decision_json"}
                ),
                "task_digest": public.digest,
                "execution_mode": {
                    "train_mean": "offline_train_mean",
                    "gears": "offline_gears",
                    "celloracle": "offline_celloracle",
                    "gwas_prior": "offline_gwas_prior",
                }.get(self.mode, "offline_saved_artifact"),
            },
        )
