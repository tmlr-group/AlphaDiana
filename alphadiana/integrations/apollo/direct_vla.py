"""Project Apollo's native batch execution into Diana's scored episode records."""

from __future__ import annotations

import json
import math
import os
import sys
import uuid
from pathlib import Path

from alphadiana.data_preprocess.robotics.protocols.robodojo_fast10 import (
    PROTOCOL as FAST_PROTOCOL,
)
from alphadiana.harness.base import AgentResponse
from alphadiana.scorer.native_episode import (
    OFFICIAL_EXCLUSION_REASON,
    validate_episode_result,
    validate_official_exclusion,
)


# The only Apollo profile whose Direct results are the Fast VLA-only control.
FAST_PROFILE = "robodojo_fast10_v1"


def validate_config(config) -> list[str]:
    options = config.agent_config
    errors = []
    if set(options) - {"apollo_config", "python_executable", "timeout"}:
        errors.append("Unsupported Apollo Direct VLA options")
    recipe = options.get("apollo_config")
    if (
        not isinstance(recipe, str)
        or not Path(recipe).is_absolute()
        or not Path(recipe).is_file()
    ):
        errors.append("apollo_config must be an absolute existing recipe path")
    executable = options.get("python_executable", sys.executable)
    if (
        not isinstance(executable, str)
        or not os.path.isabs(executable)
        or not Path(executable).is_file()
        or not os.access(executable, os.X_OK)
    ):
        errors.append("python_executable must be an absolute executable path")
    timeout = options.get("timeout", 3600)
    if type(timeout) not in (int, float) or not 0 < timeout < math.inf:
        errors.append("timeout must be positive finite batch seconds")
    for name, expected in (("num_samples", 1), ("task_retries", 0), ("redo_all", True)):
        if getattr(config, name) != expected:
            errors.append(f"Apollo Direct VLA requires {name}={expected}")
    if config.benchmark_name not in {"libero", "liberopro", "robocasa", "robodojo"}:
        errors.append(
            "Apollo Direct VLA requires a supported native robotics benchmark"
        )
    return errors


class ApolloDirectVLA:
    """Run one run-owned Apollo batch and admit each finalized episode.

    The batch has its own run-level identity instead of living under the first
    task's artifact directory, so a late batch failure cannot hide the episodes
    Apollo already finalized. ``DirectVLABatchError.batch`` — or the partial
    ``batch.json`` its worker durably wrote — is the supported readback for
    individually finalized outcomes; the batch and every episode that did not
    finalize stay explicitly incomplete.
    """

    def __init__(self, config):
        from alphaapollo.domains.robotics import execution

        if execution.DIRECT_VLA_API_VERSION != 1:
            raise ValueError("Unsupported Apollo Direct VLA API")
        self.execution = execution
        self.config = dict(config)
        self.plan = None
        self.batch = None
        self.batch_error = None
        self.batch_id = None

    def prepare(self, tasks, *, concurrency, cancelled):
        self.plan = [
            {"task_id": task.task_id, "episode": dict(task.metadata["robotics"])}
            for task in tasks
        ]
        self.concurrency = concurrency
        self.cancelled = cancelled
        # A fresh run-level identity per prepared batch; the directory name
        # never derives from a task, so no single task owns the batch evidence.
        self.batch_id = uuid.uuid4().hex
        self.batch = None
        self.batch_error = None

    def solve(self, task, sandbox=None):
        if sandbox is not None or self.plan is None:
            raise ValueError(
                "Run Apollo Direct VLA through Diana Runner without a sandbox"
            )
        if self.batch is None:
            self._execute_batch(task)
        result = dict(self.batch["episodes"][task.task_id])
        files = self._batch_files()
        evidence_error = None
        try:
            files.update(self._evidence_files(result))
        except (OSError, ValueError) as error:
            evidence_error = error
        response = AgentResponse(
            answer=result.get("success"),
            response_json=result,
            wall_time_sec=result.get("wall_seconds", 0.0),
            finish_reason=result.get("stop_reason", "error"),
            artifact_manifest={"files": files},
            metadata=self._batch_metadata(),
        )
        # The evaluation profile that decoded this episode, from Apollo's batch.
        profile = result.get("profile_id")
        response.metadata["apollo_profile_id"] = profile
        if (
            task.metadata["robotics"].get("protocol") == FAST_PROTOCOL
            and profile != FAST_PROFILE
        ):
            # E.g. the official-client loop: a diagnostic, never the Fast control.
            response.metadata["fast10_diagnostic_only"] = True
        if evidence_error is not None:
            response.answer = None
            raise self._execution_error(
                f"Apollo episode evidence is unreadable: {evidence_error}", response
            ) from evidence_error
        self._finalize_response(task, response)
        return response

    def _execute_batch(self, task):
        """Start the batch once under its run-level directory, keeping its readback."""

        lifecycle = task.metadata.get("_lifecycle_path")
        if (
            not lifecycle
            or not isinstance(lifecycle, str)
            or not Path(lifecycle).is_absolute()
        ):
            raise ValueError(
                "Run Apollo Direct VLA through Diana Runner to bind its run directory"
            )
        # Runner writes <run>/lifecycle/<task>.jsonl; run artifacts live beside it.
        # Every task of the run resolves the same root, so whichever task solves
        # first, the batch lands in one shared run-level directory.
        self.artifact_root = Path(lifecycle).resolve().parent.parent / "artifacts"
        self.directory = self.artifact_root / "direct_vla" / f"batch-{self.batch_id}"
        try:
            batch = self.execution.execute_batch(
                self.config["apollo_config"],
                episodes=self.plan,
                output_dir=self.directory,
                concurrency=self.concurrency,
                timeout_s=self.config.get("timeout", 3600),
                python_executable=self.config.get("python_executable", sys.executable),
                cancelled=self.cancelled,
            )
            if batch.get("api_version") != 1 or set(batch.get("episodes") or {}) != {
                p["task_id"] for p in self.plan
            }:
                raise ValueError("Apollo returned a different episode plan")
            self.batch = batch
        except Exception as error:
            self._retain_partial_batch(error)

    def _retain_partial_batch(self, error):
        """Keep the finalized episodes a failed batch still vouches for."""

        batch = getattr(error, "batch", None)
        if not isinstance(batch, dict):
            # A worker that died before raising still durably wrote its
            # finalized episodes to batch.json; that file is the readback.
            batch = self._read_partial_batch()
        self.batch_error = f"{type(error).__name__}: {error}"
        episodes = batch.get("episodes")
        if (
            batch.get("api_version") != 1
            or not isinstance(episodes, dict)
            or not set(episodes) <= {p["task_id"] for p in self.plan}
        ):
            # An unreadable or foreign projection cannot vouch for any
            # episode; every task stays explicitly unfinished instead.
            self.batch = {"api_version": 1, "completed": False, "episodes": {}}
        else:
            self.batch = batch
        episodes = self.batch["episodes"]
        for entry in self.plan:
            episodes.setdefault(
                entry["task_id"],
                {
                    "completed": False,
                    "success": None,
                    "stop_reason": "error",
                    "error": "episode did not finalize before the batch ended",
                    "action_count": 0,
                    "inference_count": 0,
                    "wall_seconds": 0.0,
                    "evidence_path": None,
                },
            )

    def _read_partial_batch(self) -> dict:
        try:
            partial = json.loads(
                (self.directory / "batch.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return {"api_version": 1, "completed": False, "episodes": {}}
        if isinstance(partial, dict) and isinstance(partial.get("episodes"), dict):
            return partial
        return {"api_version": 1, "completed": False, "episodes": {}}

    def _batch_files(self) -> dict[str, str]:
        files = {}
        for name in ("request.json", "batch.json", "worker.log"):
            path = self.directory / name
            if path.is_file() and not path.is_symlink():
                files["apollo_" + name] = path.relative_to(
                    self.artifact_root
                ).as_posix()
        return files

    def _evidence_files(self, result) -> dict[str, str]:
        evidence_path = result.get("evidence_path")
        if not evidence_path:
            return {}
        path = (self.directory / evidence_path).resolve(strict=True)
        if not path.is_relative_to(self.directory.resolve()):
            raise ValueError("Apollo evidence escapes its execution directory")
        return {
            "apollo_" + Path(evidence_path).as_posix(): path.relative_to(
                self.artifact_root.resolve()
            ).as_posix()
        }

    def _batch_metadata(self) -> dict:
        metadata = {
            "execution_mode": "direct_vla",
            "execution_owner": "alphaapollo",
            "batch_id": self.batch_id,
            "batch_completed": self.batch.get("completed") is True,
        }
        if self.batch_error is not None:
            metadata["batch_error"] = self.batch_error
        if "end_to_end_seconds" in self.batch:
            metadata["batch_end_to_end_seconds"] = self.batch["end_to_end_seconds"]
        return metadata

    def _finalize_response(self, task, response) -> None:
        """Admit a finalized episode; keep every other case explicitly unscored."""

        try:
            validate_episode_result(task, response)
        except ValueError as error:
            try:
                validate_official_exclusion(task, response)
            except ValueError:
                raise self._execution_error(
                    self._failure_message(response, error), response
                ) from error
            # A verified official RoboDojo exclusion is its own outcome: the
            # record stays unscored and outside the success-rate denominator.
            response.answer = None
            response.finish_reason = OFFICIAL_EXCLUSION_REASON

    def _execution_error(self, message, response):
        from alphadiana.harness.direct_vla.agent import DirectVLAExecutionError

        response.answer = None
        return DirectVLAExecutionError(message, response)

    def _failure_message(self, response, error) -> str:
        episode = response.response_json.get("error") or str(error)
        if self.batch_error is not None:
            return f"{self.batch_error}; {episode}"
        return str(episode)
