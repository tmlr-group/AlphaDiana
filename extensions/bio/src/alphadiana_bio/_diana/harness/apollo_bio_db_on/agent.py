"""Evaluate the public Apollo runtime without replacing its Pi or STATE lifecycle."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent


class StartupCheckComplete(RuntimeError):
    """An intentional incomplete unit after one verified real Hallmark episode."""

    def __init__(self, response):
        super().__init__(
            "startup check complete; remaining Hallmarks were not executed"
        )
        self.partial_response = response


@register_agent("apollo_bio_db_on")
class ApolloBioDBOn(Agent):
    name = "apollo_bio_db_on"
    owns_task_runtime = True
    runtime_isolation_mode = "task-owned-resident-state"

    def setup(self, config):
        from alphaapollo.domains.bio.db_on import DBOnRuntime
        from alphaapollo.domains.bio.db_on.inputs import require, sha

        require(
            set(config) == {"deployment", "sha256", "output_root", "startup_only"}
            and type(config["startup_only"]) is bool,
            "invalid Apollo DB-on subject config",
        )
        self.path = Path(config["deployment"]).resolve()
        self.digest = sha(self.path)
        require(self.digest == config["sha256"], "subject deployment changed")
        self.output = Path(config["output_root"]).resolve()
        self.output.mkdir(parents=True, exist_ok=False)
        self.startup_only = config["startup_only"]
        self.runtime = DBOnRuntime(self.path)
        self.runtime.__enter__()

    def solve(self, task, sandbox=None):
        from alphaapollo.domains.bio.db_on.episode import save
        from alphaapollo.domains.bio.db_on.evidence import read_episode
        from alphaapollo.domains.bio.db_on.inputs import require, sha

        public = json.loads(task.problem)
        cell, split = public["cell_line"], public["official_split"]
        frozen = self.runtime.cells[cell]
        expected = frozen.problem(split, frozen.hallmarks[0])
        expected.pop("hallmark")
        require(
            public == {**expected, "hallmarks": frozen.hallmarks},
            "Diana task and Apollo deployment differ",
        )
        directory = self.output / task.task_id
        directory.mkdir()
        episodes = {}
        for hallmark in public["hallmarks"]:
            output = directory / "episodes" / hallmark
            self.runtime.run(cell=cell, split=split, hallmark=hallmark, output=output)
            read_episode(frozen, split, hallmark, output)
            episodes[hallmark] = sha(output / "episode.json")
            if self.startup_only:
                seal = directory / "startup.json"
                save(
                    seal,
                    {
                        "status": "startup_only_unscored",
                        "public": public,
                        "deployment_sha256": self.digest,
                        "episodes": episodes,
                    },
                )
                raise StartupCheckComplete(
                    AgentResponse(
                        answer=None,
                        finish_reason="startup_only",
                        metadata={
                            "startup_only": {"path": str(seal), "sha256": sha(seal)}
                        },
                    )
                )
        seal = directory / "prediction-seal.json"
        save(
            seal,
            {
                "status": "complete",
                "public": public,
                "deployment_sha256": self.digest,
                "episodes": episodes,
            },
        )
        return AgentResponse(
            answer={"path": str(seal), "sha256": sha(seal)}, finish_reason="complete"
        )

    def teardown(self):
        if hasattr(self, "runtime"):
            self.runtime.close()
