"""A frozen Studio asset consumer over Core generation and the existing Runner."""

from __future__ import annotations

import threading
from pathlib import Path

from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent
from alphadiana.harness.studio.generation import (
    GenerationControl,
    admit,
    budget,
    generate,
)
from alphadiana.results.review import contracts


@register_agent("studio_llm")
class StudioAgent(Agent):
    name = "studio_llm"
    version = "v1"

    @classmethod
    def validate_experiment_config(cls, config):
        try:
            if config.num_samples != 1 or config.task_retries != 0 or config.redo_all:
                raise ValueError(
                    "Frozen Studio experiments require one sample, no retries and no in-place redo"
                )
            instance = cls()
            instance.setup({**config.agent_config, "api_key": "validation-only"})
            previous = Path(config.output_dir) / config.run_id / "run_manifest.json"
            if previous.is_file():
                import json

                if (
                    json.loads(previous.read_text()).get("agent_identity")
                    != instance.execution_identity()
                ):
                    raise ValueError("Frozen Studio assets changed; use a new run_id")
        except (ValueError, TypeError, KeyError, OSError) as error:
            return [str(error)]
        return []

    def setup(self, config):
        if not isinstance(config, dict) or set(config) != {
            "manifests",
            "limits",
            "api_key",
        }:
            raise ValueError(
                "studio_llm requires frozen task manifests, limits and an ephemeral api_key"
            )
        manifests = config["manifests"]
        if not isinstance(manifests, dict) or not manifests:
            raise ValueError("Frozen Studio task manifests are required")
        budget(config["limits"], calls=len(manifests))
        for task_id, manifest in manifests.items():
            contracts.text(task_id, "task_id")
            admit(manifest, config["limits"], request_id="validation-only")
        self.manifests = manifests
        self.limits = config["limits"]
        self.secret = config["api_key"]
        self._lock = threading.Lock()
        self._started = set()
        self._cancel = threading.Event()

    def execution_identity(self):
        return contracts.digest(
            {
                "manifests": self.manifests,
                "limits": self.limits,
                "consumer": "studio_llm.v1",
            }
        )

    def solve(self, task, sandbox=None):
        if sandbox is not None or task.attachments:
            raise ValueError(
                "Studio text consumer does not admit an environment or media inputs"
            )
        manifest = self.manifests.get(task.task_id)
        if manifest is None:
            raise ValueError("Task was not in the frozen generation admission")
        with self._lock:
            if (
                task.task_id in self._started
                or len(self._started) >= self.limits["max_calls"]
            ):
                raise ValueError(
                    "Studio generation already dispatched or budget exhausted"
                )
            self._started.add(task.task_id)
        result = generate(
            manifest,
            self.limits,
            request_id=f"studio:{task.task_id}:{manifest['sha256']}",
            secret=self.secret,
            control=GenerationControl(self._cancel, self.limits["deadline_seconds"]),
        )
        assets = manifest["content"]["assets"]["content"]
        return AgentResponse(
            answer=result["content"],
            raw_output=result["content"],
            token_usage=result["usage"],
            wall_time_sec=result["seconds"],
            request_messages=assets["messages"],
            finish_reason=result["finish_reason"],
            metadata={
                "execution_started_at": result["execution_started_at"],
                "execution_clock_basis": result["clock_basis"],
                "studio_manifest_sha256": manifest["sha256"],
                "resolved_assets": manifest["content"]["assets"],
                "backend_metadata": result["backend_metadata"],
                "trainable": result["trainable"],
            },
        )

    def teardown(self):
        self._cancel.set()
        self.secret = ""
