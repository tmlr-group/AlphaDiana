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
        from alphadiana.bio.score_artifact import canonical_digest

        return canonical_digest(
            {
                "mode": self.mode,
                "artifacts": {
                    k: v.model_dump(mode="json") for k, v in self.artifacts.items()
                },
            }
        )

    def setup(self, config):
        from alphadiana.bio.score_artifact import BoundFile

        self.mode = config.get("mode", "train_mean")
        if self.mode not in {
            "train_mean",
            "gears",
            "artifact",
            "apollo_run",
            "celloracle",
        } or set(config) - {
            "mode",
            "artifacts",
        }:
            raise ValueError(
                "direct_bio requires mode train_mean, gears, artifact, apollo_run or celloracle"
            )
        raw = config.get("artifacts", {})
        if (
            not isinstance(raw, dict)
            or (
                self.mode in {"gears", "artifact", "apollo_run", "celloracle"}
                and not raw
            )
            or (self.mode == "train_mean" and raw)
        ):
            raise ValueError(
                "saved-score modes require nonempty task-bound artifact references"
            )
        try:
            self.artifacts = {
                k: BoundFile.model_validate_json(json.dumps(v)) for k, v in raw.items()
            }
        except (ValueError, TypeError):
            raise ValueError("invalid saved-artifact binding configuration") from None

    def solve(self, task, sandbox=None):
        from alphadiana.bio.score_artifact import (
            BioPublicTask,
            CandidateScores,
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
            from alphadiana.bio.gears_artifact import load_gears_candidate_scores

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no saved GEARS artifact for this Bio task")
            scores = load_gears_candidate_scores(public, ref, Path.cwd())
        elif self.mode == "apollo_run":
            from alphadiana.bio.apollo_artifact import import_apollo_run

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no locked Apollo run for this Bio task")
            scores = import_apollo_run(public, ref, Path.cwd())
        elif self.mode == "celloracle":
            from alphadiana.bio.celloracle_artifact import celloracle_scores

            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no bound CellOracle specification for this Bio task")
            scores = celloracle_scores(public, ref, Path.cwd())
        else:
            ref = self.artifacts.get(task.task_id)
            if ref is None:
                raise ValueError("no saved score artifact for this Bio task")
            try:
                scores = CandidateScores.model_validate_json(ref.read(Path.cwd()))
            except ValueError:
                raise ValueError("invalid saved candidate-score artifact") from None
            if scores.method.kind == "celloracle":
                raise ValueError(
                    "direct_bio mode 'artifact' does not accept 'celloracle'; use its dedicated mode"
                )
        scores.submission(public)
        text = scores.model_dump_json()
        return AgentResponse(
            answer=text,
            raw_output=text,
            metadata={
                "method": scores.method.model_dump(mode="json"),
                "task_digest": public.digest,
                "execution_mode": {
                    "train_mean": "offline_train_mean",
                    "gears": "offline_gears",
                    "celloracle": "offline_celloracle",
                }.get(self.mode, "offline_saved_artifact"),
            },
        )
